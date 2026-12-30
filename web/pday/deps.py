"""외부 조회 묶음. 테스트와 평가는 이것만 가짜로 바꿔 끼운다."""
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime

import httpx

from .clients import kakao, lotte, tmap
from .clients.tmap import CarRoute, TransitRoute, WalkRoute
from .models import Ambiguous, LotteHome, Performance, Place, PlaySeq


@dataclass
class Deps:
    home: Callable[[], Awaitable[LotteHome]]
    seqs: Callable[[str, str, str], Awaitable[tuple[PlaySeq, ...]]]  # (지점 id, 날짜, 영화 코드 또는 "")
    geocode: Callable[[str], Awaitable[Place | Ambiguous | None]]
    car: Callable[..., Awaitable[CarRoute | None]]
    walk: Callable[..., Awaitable[WalkRoute | None]]
    transit: Callable[..., Awaitable[tuple[TransitRoute, ...] | None]]
    now: Callable[[], datetime] = field(default=datetime.now)
    stages: Callable[[], tuple[Performance, ...] | None] = field(default=lambda: None)  # 받아 둔 공연. 아직 없으면 None


def real_deps(client: httpx.AsyncClient, stages: Callable[[], tuple[Performance, ...] | None] = lambda: None) -> Deps:
    return Deps(
        home=lambda: lotte.get_home(client),
        seqs=lambda cinema_id, date, code: lotte.get_play_seqs(client, cinema_id, date, code),
        geocode=lambda text: kakao.geocode(client, text),
        car=lambda a, b: tmap.car_route(client, a, b),
        walk=lambda a, b: tmap.walk_route(client, a, b),
        transit=lambda a, b: tmap.transit_routes(client, a, b),
        stages=stages,
    )
