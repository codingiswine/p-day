"""P의 하루 화면과 라우트. 실행: uv run --env-file ../.env uvicorn pday.main:app --port 8000"""
import asyncio
import logging
import os
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .clients.lotte import booking_url
from .clients.tmap import format_leg, kakao_map_url
from .deps import Deps, real_deps
from .fmt import km, say, say_date, wait
from .geo import haversine_km
from .limits import daily_cap, per_ip
from .now import search_now
from .search import Fix, Query, coords, find, search_form
from .understand import MAX_TEXT, Llm, openai_llm, slots, to_ask, understand

BASE = Path(__file__).parent
log = logging.getLogger("pday")
ROUTE_MAX_KM = 25  # 가는 길: 출발지가 도착 극장에서 이만큼 안이어야 조회한다(남의 키로 아무 경로나 묻는 프록시 방지)
ROUTE_TTL = 10 * 60  # 같은 출발지(약 100m)·극장 경로는 10분 재사용. TMAP 약관상 24시간 넘게 보관하지 않는다


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name) or default)


def _s(v: str) -> str:
    return v[:60]


def create_app(make_deps: Callable[[], Deps] | None = None, llm: Llm | None = None) -> FastAPI:
    client = httpx.AsyncClient()

    @asynccontextmanager
    async def lifespan(_app):
        yield
        await client.aclose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    make = make_deps or (lambda: real_deps(client))
    if llm is None and os.environ.get("OPENAI_API_KEY"):
        llm = openai_llm(os.environ.get("TODAY_MODEL") or "gpt-5.4-mini")
    llm_cap = daily_cap(_env_int("TODAY_LLM_DAILY_CAP", 1000))
    search_limit = Depends(per_ip(_env_int("TODAY_SEARCH_PER_MIN", 20)))
    route_limit = Depends(per_ip(_env_int("TODAY_ROUTE_PER_MIN", 10)))
    route_cache: dict[str, tuple[float, dict]] = {}

    templates = Jinja2Templates(directory=BASE / "templates")
    templates.env.globals.update(
        say=say, km=km, wait=wait, say_date=say_date, booking_url=booking_url,
        legacy_url=os.environ.get("LEGACY_URL", "http://localhost:3000/movies"),
    )
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    def page(request: Request, name: str, status_code: int = 200, **ctx):
        return templates.TemplateResponse(request, name, ctx, status_code=status_code)

    def prompt(request: Request, q: Query, fix: Fix | None = None, text: str = ""):
        return page(request, "prompt.html", q=q, fix=fix, text=text)

    @app.get("/")
    async def home(request: Request, movie: str | None = None, day: str = "", time: str = "", place: str = ""):
        # "문장 고치기"로 돌아오면 쓴 값을 그대로 채운다.
        if movie is not None:
            return prompt(request, Query(_s(movie), _s(day), _s(time), _s(place)))
        # 첫 화면 예시는 지금 예매율 1위 영화. 롯데가 안 되면 빈칸으로 둔다.
        try:
            example = (await make().home()).movies[0].name
        except Exception:
            example = ""
        return prompt(request, Query(example, "오늘", "저녁 7시", ""))

    @app.get("/today/movie", dependencies=[search_limit])
    async def movie_search(request: Request, movie: str = "", day: str = "", time: str = "",
                           place: str = "", lat: str = "", lng: str = ""):
        q = Query(_s(movie), _s(day), _s(time), _s(place), _s(lat), _s(lng))
        try:
            result = await search_form(q, make())
        except Exception:
            log.exception("search failed")
            return page(request, "result.html", 502, q=q, result=None)
        if isinstance(result, Fix):
            return prompt(request, q, result)
        return page(request, "result.html", q=q, result=result)

    # 첫 화면 맨 위 "지금 볼 수 있는 영화!!"(귀찮아 모드). 위치만 쓴다.
    @app.get("/today/now", dependencies=[search_limit])
    async def now_search(request: Request, movie: str = "", day: str = "", time: str = "",
                         place: str = "", lat: str = "", lng: str = ""):
        q = Query(_s(movie), _s(day), _s(time), _s(place), _s(lat), _s(lng))
        try:
            result = await search_now(q.place, q.lat, q.lng, make())
        except Exception:
            log.exception("now failed")
            return page(request, "result.html", 502, q=q, result=None)
        if isinstance(result, Fix):
            return prompt(request, q, result)
        return page(request, "now.html", q=q, pick=result)

    # 문장 입력. LLM은 문장을 칸 값으로 바꾸는 데만 한 번 쓴다. 문장과 좌표는 로그에 남기지 않는다.
    @app.get("/today/ask", dependencies=[search_limit])
    async def ask(request: Request, text: str = ""):
        text = text[:MAX_TEXT]
        if not text.strip():
            return prompt(request, Query(), Fix("text", "하고 싶은 걸 적어 주세요."), text)
        if llm is None or not llm_cap():
            return prompt(request, Query(), Fix("text", "지금은 문장 해석을 쓸 수 없어요. 아래 칸으로 입력해 주세요."), text)
        deps = make()
        try:
            understood, tokens = await understand(text, deps.now(), llm)
            log.info("[today] ask tokens=%d", tokens)
            if understood is None:
                return prompt(request, Query(), Fix("text", "문장을 이해하지 못했어요. 아래 칸으로 입력해 주세요."), text)
            result = await find(to_ask(understood), deps)
        except Exception:
            log.exception("ask failed")
            return page(request, "result.html", 502, q=Query(), result=None)
        q = slots(understood)
        if isinstance(result, Fix):
            return prompt(request, q, result, text)
        return page(request, "result.html", q=q, result=result)

    return app


app = create_app()
