"""귀찮아 모드: 위치만 받아, 지금 출발해 도착할 수 있는 회차 중
가장 가까운 극장의 가장 빠른 것 1개. LLM은 쓰지 않는다."""
import asyncio
from dataclasses import dataclass

from .deps import Deps
from .geo import haversine_km, round_half_up
from .models import Point
from .rules import Show
from .models import Ambiguous
from .search import NEED_PLACE, PLACE_NOT_FOUND, Fix, coords, which_place
from .when import to_min

THEATERS = 3
COUNT = 3  # 맨 앞 1편 + 시간이 빠듯할 때 고를 회차 2개
MAX_KM = 20
SPARE = 5  # 도착해서 자리에 앉을 여유(분)


@dataclass(frozen=True)
class Travel:
    mode: str  # "walk" | "car": 맞춰 볼 수 있는지 따질 때 쓰는 수단
    minutes: int
    walk_minutes: int  # 어느 거리든 걸어서 걸리는 시간도 보여 준다


@dataclass(frozen=True)
class NowPick:
    show: Show
    in_minutes: int
    travel: Travel


def estimate_travel(km: float) -> Travel:
    """TMAP을 부르지 않고 거리로 이동 시간을 어림한다. 도로는 직선보다 약 1.3배 길다.
    ponytail: 어림값이다. 정확해야 하면 고른 극장만 TMAP으로 다시 측정한다."""
    road = km * 1.3
    walk = max(1, round_half_up(road / 4.5 * 60))
    if road <= 1.5:
        return Travel("walk", walk, walk)
    return Travel("car", round_half_up(road / 25 * 60) + 5, walk)


async def search_now(place: str, lat: str, lng: str, deps: Deps) -> Fix | list[NowPick]:
    """맨 앞은 가장 가까운 극장에서 지금 출발해 볼 수 있는 가장 빠른 회차.
    그 뒤로 시간이 빠듯할 때 고를 회차를 더 붙인다: 가까운 극장 3곳에서 그보다 늦게 시작하는 회차, 시작이 빠른 순.
    볼 수 있는 회차가 없으면 빈 목록."""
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
    near = [x for x in by_km if x[1] <= MAX_KM][:THEATERS]
    lists = await asyncio.gather(*(deps.seqs(c.id, today, "") for c, _ in near), return_exceptions=True)

    main: NowPick | None = None
    reachable: list[NowPick] = []
    for (cinema, km), seqs in zip(near, lists):
        if isinstance(seqs, BaseException):  # 한 지점이 실패해도 나머지로 고른다
            continue
        travel = estimate_travel(km)
        ok = sorted(
            (s for s in seqs if s.movie and s.seats_left > 0 and to_min(s.start) >= now_min + travel.minutes + SPARE),
            key=lambda s: to_min(s.start),
        )
        found = [NowPick(Show(today, cinema, km, s.movie, s.start, s.screen, s.seats_left), to_min(s.start) - now_min, travel) for s in ok]
        reachable += found
        if main is None and found:
            main = found[0]
    if main is None:
        return []
    later = sorted((p for p in reachable if p.in_minutes > main.in_minutes), key=lambda p: (p.in_minutes, p.show.km))
    return [main, *later[: COUNT - 1]]
