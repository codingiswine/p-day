"""귀찮아 모드: 위치만 받아, 지금 출발해 도착할 수 있는 회차 중
가장 가까운 극장의 가장 빠른 것 1개. LLM은 쓰지 않는다."""
from dataclasses import dataclass

from .deps import Deps
from .geo import haversine_km, round_half_up
from .models import Point
from .rules import Show
from .models import Ambiguous
from .search import NEED_PLACE, PLACE_NOT_FOUND, Fix, coords, which_place
from .when import to_min

THEATERS = 3
MAX_KM = 20
SPARE = 5  # 도착해서 자리에 앉을 여유(분)


@dataclass(frozen=True)
class Travel:
    mode: str  # "walk" | "car"
    minutes: int


@dataclass(frozen=True)
class NowPick:
    show: Show
    in_minutes: int
    travel: Travel


def estimate_travel(km: float) -> Travel:
    """TMAP을 부르지 않고 거리로 이동 시간을 어림한다. 도로는 직선보다 약 1.3배 길다.
    ponytail: 어림값이다. 정확해야 하면 고른 극장만 TMAP으로 다시 측정한다."""
    road = km * 1.3
    if road <= 1.5:
        return Travel("walk", max(1, round_half_up(road / 4.5 * 60)))
    return Travel("car", round_half_up(road / 25 * 60) + 5)


async def search_now(place: str, lat: str, lng: str, deps: Deps) -> Fix | NowPick | None:
    origin = coords(lat, lng)
    if origin is None:
        if not place.strip():
            return Fix("place", NEED_PLACE)
        p = await deps.geocode(place.strip())
        if p is None:
            return Fix("place", PLACE_NOT_FOUND)
        if isinstance(p, Ambiguous):
            return which_place(place.strip(), p)
        origin = Point(p.lat, p.lng)

    now = deps.now()
    now_min = now.hour * 60 + now.minute
    today = now.date().isoformat()
    home = await deps.home()
    by_km = sorted(((c, haversine_km(origin, c)) for c in home.cinemas), key=lambda x: x[1])
    for cinema, km in [x for x in by_km if x[1] <= MAX_KM][:THEATERS]:
        travel = estimate_travel(km)
        try:
            seqs = await deps.seqs(cinema.id, today, "")
        except Exception:
            continue
        ok = [s for s in seqs if s.movie and s.seats_left > 0 and to_min(s.start) >= now_min + travel.minutes + SPARE]
        if ok:
            s = min(ok, key=lambda s: to_min(s.start))
            return NowPick(Show(today, cinema, km, s.movie, s.start, s.screen, s.seats_left), to_min(s.start) - now_min, travel)
    return None
