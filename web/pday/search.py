"""칸 값(또는 문장 해석 값)을 검증하고, 가까운 극장의 회차를 모아 결과 규칙으로 고른다."""
import asyncio
import math
from dataclasses import dataclass, replace

from .deps import Deps
from .fmt import say_date
from .geo import SPARE, estimate_travel, haversine_km
from .match import match_movie, movie_key
from .models import Ambiguous, Movie, Point
from .rules import COUNT, Show, pick, take
from .when import TimeRange, hhmm, parse_day, parse_time, to_min

NEAR = 5
MAX_KM = 20
MAX_COMBOS = 4  # 날짜 × 장소 조합 상한
REST_OF_DAY = 30 * 60  # 자정을 넘긴 "25:10" 회차까지
NEED_PLACE = "위치를 적거나 현재 위치로 채워 주세요."
PLACE_NOT_FOUND = "그 위치를 찾지 못했어요. 동네 이름이나 건물 이름으로 적어 주세요."


def which_place(text: str, a: Ambiguous) -> "Fix":
    return Fix("place", f"같은 이름이 여러 지역에 있어요. 어느 {text}인가요? 목록에 없으면 \"광주 충장로\"처럼 지역 이름을 붙여 적어 주세요.", a.options)


@dataclass(frozen=True)
class Ask:
    dates: tuple[str, ...]  # "YYYY-MM-DD"
    time: TimeRange | None
    places: tuple[str, ...] = ()  # 좌표로 바꿀 위치 글자
    origin: Point | None = None  # 현재 위치 좌표가 있으면 places 대신 쓴다
    movie: str | None = None


@dataclass(frozen=True)
class Fix:
    field: str  # "movie" | "day" | "time" | "place" | "text"
    message: str
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class Found:
    picks: tuple[Show, ...]
    origin: Point
    movie: Movie | None
    note: str | None = None


@dataclass(frozen=True)
class Query:
    """칸 입력 그대로의 글자."""
    movie: str = ""
    day: str = ""
    time: str = ""
    place: str = ""
    lat: str = ""
    lng: str = ""


def coords(lat: str, lng: str) -> Point | None:
    try:
        p = Point(float(lat), float(lng))
    except ValueError:
        return None
    ok = math.isfinite(p.lat) and math.isfinite(p.lng) and abs(p.lat) <= 90 and abs(p.lng) <= 180
    return p if ok else None


async def search_form(q: Query, deps: Deps) -> Fix | Found:
    origin = coords(q.lat, q.lng)
    if not q.time.strip():
        return Fix("time", "시간을 적어 주세요.")
    if not q.place.strip() and origin is None:
        return Fix("place", NEED_PLACE)
    # 날짜를 비우면 오늘.
    day = parse_day(q.day, deps.now()) if q.day.strip() else deps.now().date().isoformat()
    if day is None:
        return Fix("day", '"오늘", "내일", "12월 25일"처럼 적어 주세요.')
    time = parse_time(q.time)
    if time is None:
        return Fix("time", '"19:00", "19", "12~15"처럼 적어 주세요.')
    places = () if origin else (q.place.strip(),)
    return await find(Ask((day,), time, places, origin, q.movie.strip() or None), deps)


async def find(ask: Ask, deps: Deps) -> Fix | Found:
    if not ask.dates:  # 문장에 날짜가 없으면 오늘
        ask = replace(ask, dates=(deps.now().date().isoformat(),))
    if ask.time is None:
        return Fix("time", "시간을 적어 주세요.")
    if not ask.places and ask.origin is None:
        return Fix("place", NEED_PLACE)

    home = await deps.home()
    dates = [d for d in ask.dates if d in home.dates]
    if not dates:
        return Fix("day", f"롯데시네마는 {home.dates[0]}부터 {home.dates[-1]}까지 예매할 수 있어요.")

    movie: Movie | None = None
    if ask.movie:
        m = match_movie(ask.movie, home.movies)
        if m.movie is None:
            if m.candidates:
                return Fix("movie", "어떤 영화인가요?", tuple(c.name for c in m.candidates))
            return Fix("movie", "지금 롯데시네마에서 상영하는 영화 중에 찾지 못했어요.")
        movie = m.movie

    if ask.origin is not None:
        origins = [ask.origin]
    else:
        found = await asyncio.gather(*(deps.geocode(t) for t in ask.places))
        for t, p in zip(ask.places, found):
            if isinstance(p, Ambiguous):
                return which_place(t, p)
        origins = [Point(p.lat, p.lng) for p in found if p]
    if not origins:
        return Fix("place", PLACE_NOT_FOUND)

    dates = dates[:MAX_COMBOS]
    origins = origins[: max(1, MAX_COMBOS // len(dates))]
    by_km = sorted(((c, min(haversine_km(o, c) for o in origins)) for c in home.cinemas), key=lambda x: x[1])
    near = [(c, km) for c, km in by_km if km <= MAX_KM][:NEAR]
    if not near:
        return Found((), origins[0], movie, f"{MAX_KM}km 안에 롯데시네마가 없어요. 위치를 바꿔 보세요.")

    now = deps.now()
    today = now.date().isoformat()
    memo: dict[str, list[Show]] = {}

    # 롯데는 특별관 이름이 붙은 같은 영화("(인피니티비전)어벤져스: 둠스데이")를 다른 코드로 둔다. 함께 조회한다.
    variants: list[Movie | None] = (
        [m for m in home.movies if movie_key(m.name) == movie_key(movie.name)] if movie else [None]
    )
    jobs = [(c, km, m) for c, km in near for m in variants]

    async def shows_on(d: str) -> list[Show]:
        if d not in memo:
            lists = await asyncio.gather(*(deps.seqs(c.id, d, m.code if m else "") for c, _, m in jobs), return_exceptions=True)
            memo[d] = [
                Show(d, c, km, m or s.movie, s.start, s.screen, s.seats_left, s.end, s.hall, s.grade)
                for (c, km, m), seqs in zip(jobs, lists)
                if not isinstance(seqs, BaseException)  # 한 지점이 실패해도 나머지로 고른다
                for s in seqs
                if m or s.movie
            ]
        return memo[d]

    one = movie is None

    now_min = now.hour * 60 + now.minute

    def reachable(s: Show) -> bool:
        # 오늘은 지금 출발해 도착할 수 있는 회차만. 이동 시간은 거리로 어림한다(TMAP 호출 없음).
        return to_min(s.start) >= now_min + estimate_travel(s.km).minutes + SPARE

    async def run(ds: list[str], rest: bool) -> tuple[Show, ...]:
        picked: list[Show] = []
        for d in ds:
            shows = await shows_on(d)
            start = ask.time.start
            if d == today:
                shows = [s for s in shows if reachable(s)]
                start = max(start, now_min)
            picked += pick(shows, start, REST_OF_DAY if rest else ask.time.end, one_per_movie=one)
        return tuple(take(picked, one, COUNT))

    if picks := await run(dates, False):
        return Found(picks, origins[0], movie)
    end = ask.time.end if ask.time.end is not None else ask.time.start + 60
    if picks := await run(dates, True):
        note = f"{hhmm(ask.time.start)}~{hhmm(end)}에는 맞는 회차가 없어서 그날 남은 회차를 보여 드려요."
        return Found(picks, origins[0], movie, note)
    # 그날 남은 회차도 없으면 다음 예매 가능일 하루만 더 본다(같은 시간대 → 그날 남은 회차).
    later = [d for d in home.dates if d > max(dates)]
    if later and (picks := await run(later[:1], False) or await run(later[:1], True)):
        note = f"{say_date(max(dates))}에는 남은 회차가 없어서 다음 날인 {say_date(later[0])} 회차를 보여 드려요."
        return Found(picks, origins[0], movie, note)
    return Found((), origins[0], movie)
