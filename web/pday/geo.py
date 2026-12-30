from dataclasses import dataclass
from math import asin, cos, floor, radians, sin, sqrt

SPARE = 5  # 도착해서 자리에 앉을 여유(분)
CAR_KMH = 20  # 시내 차 속도. TMAP 85쌍 측정 중앙값 20.4km/h(eval/travel.py, 2026-12-30). 25면 차로 가는 71쌍 중 8쌍이 5분 넘게 늦었다


def haversine_km(a, b) -> float:
    """lat·lng가 있는 두 값 사이의 직선거리(km)."""
    d_lat = radians(b.lat - a.lat)
    d_lng = radians(b.lng - a.lng)
    h = sin(d_lat / 2) ** 2 + cos(radians(a.lat)) * cos(radians(b.lat)) * sin(d_lng / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def round_half_up(x: float) -> int:
    """JS Math.round와 같게 .5는 올린다(파이썬 round는 짝수 쪽으로 간다)."""
    return floor(x + 0.5)


@dataclass(frozen=True)
class Travel:
    mode: str  # "walk" | "car": 맞춰 볼 수 있는지 따질 때 쓰는 수단
    minutes: int
    walk_minutes: int  # 어느 거리든 걸어서 걸리는 시간도 보여 준다


def estimate_travel(km: float) -> Travel:
    """TMAP을 부르지 않고 거리로 이동 시간을 어림한다. 도로는 직선보다 약 1.3배 길다.
    ponytail: 어림값이다. 정확해야 하면 고른 극장만 TMAP으로 다시 측정한다."""
    road = km * 1.3
    walk = max(1, round_half_up(road / 4.5 * 60))
    if road <= 1.5:
        return Travel("walk", walk, walk)
    return Travel("car", round_half_up(road / CAR_KMH * 60) + 5, walk)
