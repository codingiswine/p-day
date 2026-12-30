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

from .clients import kopis
from .clients.lotte import cinema_url
from .clients.tmap import describe, kakao_map_url
from .deps import Deps, real_deps
from .fmt import clock, grade, km, room, say_date, wait
from .geo import haversine_km
from .limits import daily_cap, per_day, per_ip
from .now import search_now
from .search import Fix, Query, coords, find, search_form
from .stage import Store, search_stage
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
    # 7일치가 700건 안팎이라 서버를 하루 두 번 다시 띄워도 넘지 않는 값. KOPIS 하루 한도는 공개된 수치가 없다.
    kopis_cap = daily_cap(_env_int("KOPIS_DAILY_CAP", 2000))
    store = Store(lambda first, last, known: kopis.fetch(client, first, last, known, kopis_cap))

    @asynccontextmanager
    async def lifespan(_app):
        # 공연은 뒤에서 미리 받는다. 다 받기 전에도 영화는 바로 쓸 수 있다.
        task = asyncio.create_task(store.keep_fresh()) if make_deps is None and os.environ.get("KOPIS_API_KEY") else None
        yield
        if task:
            task.cancel()
        await client.aclose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    make = make_deps or (lambda: real_deps(client, store.get))
    if llm is None and os.environ.get("OPENAI_API_KEY"):
        llm = openai_llm(os.environ.get("TODAY_MODEL") or "gpt-5.4-mini")
    llm_cap = daily_cap(_env_int("TODAY_LLM_DAILY_CAP", 100))  # 공개 서버 비용 상한. 하루 최대 약 100회 × 800토큰
    search_limit = Depends(per_ip(_env_int("TODAY_SEARCH_PER_MIN", 20)))
    route_limit = Depends(per_ip(_env_int("TODAY_ROUTE_PER_MIN", 10)))
    # IP별 제한과 별개로 서버 전체 하루 상한. 키가 남의 손에 쓰이거나 봇넷이 IP를 바꿔도 이 이상은 안 나간다.
    search_cap = Depends(per_day(_env_int("TODAY_SEARCH_DAILY_CAP", 2000)))  # 카카오 장소 검색 + 롯데 조회
    route_cap = daily_cap(_env_int("TODAY_ROUTE_DAILY_CAP", 300))  # TMAP 자동차·도보 2건씩, 무료 1,000건 안
    transit_cap = daily_cap(_env_int("TODAY_TRANSIT_DAILY_CAP", 10))  # TMAP 대중교통 무료 한도
    route_cache: dict[str, tuple[float, dict]] = {}

    templates = Jinja2Templates(directory=BASE / "templates")
    templates.env.globals.update(
        clock=clock, km=km, wait=wait, say_date=say_date, grade=grade, room=room, cinema_url=cinema_url,
        kopis_source=kopis.SOURCE,
        asset_v=int(time.time()),  # 서버를 다시 띄우면 브라우저가 CSS·JS를 새로 받는다
        legacy_url=os.environ.get("LEGACY_URL", "http://localhost:3000/movies"),
    )
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

    # 인라인 스크립트·스타일이 없어서 자기 사이트와 구글 폰트만 허용한다. 화면 주입이 생겨도 남의 스크립트는 못 돈다.
    CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
           "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
           "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = CSP
        return response

    def page(request: Request, name: str, status_code: int = 200, **ctx):
        return templates.TemplateResponse(request, name, ctx, status_code=status_code)

    def prompt(request: Request, q: Query, fix: Fix | None = None, text: str = "", stage: bool = False):
        # stage: 공연 찾기에서 되물었다. 후보를 고르면 공연 찾기로 다시 보낸다.
        return page(request, "prompt.html", q=q, fix=fix, text=text, stage=stage)

    @app.get("/")
    async def home(request: Request, movie: str | None = None, day: str = "", time: str = "", place: str = ""):
        # "문장 고치기"로 돌아오면 쓴 값을 그대로 채운다.
        if movie is not None:
            return prompt(request, Query(_s(movie), _s(day), _s(time), _s(place)))
        # 첫 화면 예시는 지금 예매율 1위 영화(특별관 이름이 붙은 항목은 건너뜀). 롯데가 안 되면 빈칸으로 둔다.
        try:
            example = next(m.name for m in (await make().home()).movies if not m.name.startswith("("))
        except Exception:
            example = ""
        return prompt(request, Query(example, "오늘", "19:00", ""))

    @app.get("/today/movie", dependencies=[search_limit, search_cap])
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
    @app.get("/today/now", dependencies=[search_limit, search_cap])
    async def now_search(request: Request, movie: str = "", day: str = "", time: str = "",
                         place: str = "", lat: str = "", lng: str = ""):
        q = Query(_s(movie), _s(day), _s(time), _s(place), _s(lat), _s(lng))
        try:
            result = await search_now(q.place, q.lat, q.lng, make())
        except Exception:
            log.exception("now failed")
            return page(request, "result.html", 502, q=q, result=None)
        if isinstance(result, Fix):
            # 버튼 옆 위치 칸에 표시한다.
            return prompt(request, q, Fix("now", result.message, result.options))
        return page(request, "now.html", q=q, picks=result)

    # 공연 찾기. "지금 볼 수 있는 공연"은 위치만, 칸 입력은 날짜·시간까지 보낸다.
    @app.get("/today/stage", dependencies=[search_limit, search_cap])
    async def stage_search(request: Request, movie: str = "", day: str = "", time: str = "",
                           place: str = "", lat: str = "", lng: str = ""):
        q = Query(_s(movie), _s(day), _s(time), _s(place), _s(lat), _s(lng))
        try:
            result = await search_stage(q, make())
        except Exception:
            log.exception("stage failed")
            return page(request, "stage.html", 502, q=q, result=None, message="위치 서비스가 잠시 응답하지 않아요. 잠시 뒤 다시 시도해 주세요.")
        if result is None:
            return page(request, "stage.html", 503, q=q, result=None, message="공연 정보를 준비하고 있어요. 1~2분 뒤 다시 시도해 주세요.")
        if isinstance(result, Fix):
            if not (q.day or q.time):
                result = Fix("now", result.message, result.options)
            return prompt(request, q, result, stage=True)
        return page(request, "stage.html", q=q, result=result)

    # 문장 입력. LLM은 문장을 칸 값으로 바꾸는 데만 한 번 쓴다. 문장과 좌표는 로그에 남기지 않는다.
    @app.get("/today/ask", dependencies=[search_limit, search_cap])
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

    # "가는 길 보기". 대중교통은 무료 한도가 작아 이때만 부른다.
    @app.get("/today/route", dependencies=[route_limit])
    async def route(flat: str = "", flng: str = "", tlat: str = "", tlng: str = ""):
        a, target = coords(flat, flng), coords(tlat, tlng)
        bad = JSONResponse({"error": "잘못된 요청"}, status_code=400)
        if a is None or target is None:
            return bad
        deps = make()
        # 도착지는 실제 롯데시네마 지점이나 받아 둔 공연장이어야 하고, 이름도 요청값이 아니라 그 목록에서 가져온다.
        known = [(p.venue.name, p.venue) for p in deps.stages() or ()]
        try:
            known += [(f"롯데시네마 {c.name}", c) for c in (await deps.home()).cinemas]
        except Exception:
            log.warning("cinema list failed")  # 공연장 길 찾기는 롯데와 상관없이 된다
        # 한 건물에 극장과 공연장이 같이 있기도 해서 가장 가까운 것을 고른다.
        name, goal = min(known, key=lambda x: haversine_km(x[1], target), default=("", None))
        if goal is None or haversine_km(goal, target) >= 0.05 or haversine_km(a, goal) > ROUTE_MAX_KM:
            return bad

        key = f"{goal.id}|{a.lat:.3f}|{a.lng:.3f}"
        now = time.monotonic()
        if (hit := route_cache.get(key)) and now - hit[0] < ROUTE_TTL:
            return hit[1]
        kakao = kakao_map_url(name, goal)
        if not route_cap():  # 하루 상한을 넘으면 TMAP을 부르지 않고 카카오맵 링크만 준다
            return {"car": None, "walk": None, "near": False, "transit": None, "kakaoUrl": kakao}
        car, walk = await asyncio.gather(deps.car(a, goal), deps.walk(a, goal))
        # 걸어서 15분 안이면 대중교통을 묻지 않는다. TMAP도 가까우면 결과를 주지 않고, 무료 한도도 아낀다.
        near = walk is not None and walk.minutes <= 15
        transit = None if near or not transit_cap() else await deps.transit(a, goal)
        body = {
            "car": car and {"minutes": car.minutes, "km": car.km, "taxiFare": car.taxi_fare},
            "walk": walk and {"minutes": walk.minutes, "km": walk.km},
            "near": near,
            "transit": [
                {"minutes": t.minutes, "transfers": t.transfers, "fare": t.fare,
                 "walkMinutes": t.walk_minutes, "steps": describe(t.legs, name)}
                for t in transit
            ] if transit else None,
            "kakaoUrl": kakao,
        }
        for k in [k for k, v in route_cache.items() if now - v[0] >= ROUTE_TTL]:
            del route_cache[k]
        # 대중교통 조회가 실패한 결과는 다시 물을 수 있게 남기지 않는다.
        if near or transit:
            route_cache[key] = (now, body)
        return body

    return app


app = create_app()
