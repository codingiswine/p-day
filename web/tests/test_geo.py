from pday.geo import haversine_km, round_half_up
from pday.models import Point


def test_seoul_to_busan_is_about_325km():
    assert 320 < haversine_km(Point(37.5665, 126.9780), Point(35.1796, 129.0756)) < 330


def test_same_point_is_zero():
    assert haversine_km(Point(37.5, 127.0), Point(37.5, 127.0)) == 0


def test_round_half_up_matches_js_math_round():
    assert [round_half_up(x) for x in (0.5, 1.5, 2.5, 2.49)] == [1, 2, 3, 2]
