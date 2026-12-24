from math import asin, cos, floor, radians, sin, sqrt


def haversine_km(a, b) -> float:
    """lat·lng가 있는 두 값 사이의 직선거리(km)."""
    d_lat = radians(b.lat - a.lat)
    d_lng = radians(b.lng - a.lng)
    h = sin(d_lat / 2) ** 2 + cos(radians(a.lat)) * cos(radians(b.lat)) * sin(d_lng / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def round_half_up(x: float) -> int:
    """JS Math.round와 같게 .5는 올린다(파이썬 round는 짝수 쪽으로 간다)."""
    return floor(x + 0.5)
