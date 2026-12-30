from datetime import datetime

from pday.models import Cinema, LotteHome, Movie, Place, PlaySeq
from pday.now import NowPick, Travel, estimate_travel, search_now
from pday.search import PLACE_NOT_FOUND, Fix
from tests.fakes import fake_deps

NOW = datetime(2026, 12, 22, 13, 0)


def s(start, name, seats=20):
    return PlaySeq(start, "23:00", "1관", seats, 40, Movie(name, name))


SEQS = {
    # 가까운점 약 0.07km → 걸어서 1분 + 여유 5분 → 13:06 이후만
    "near": [s("13:05", "너무 빠름"), s("13:20", "A"), s("13:40", "A"), s("14:00", "매진", 0)],
    # 중간점 약 2.5km → 차로 13분 → 13:18 이후만
    "mid": [s("13:10", "C"), s("13:50", "C")],
}
HOME = LotteHome(
    (Cinema("far", "먼점", 37.52, 127.06), Cinema("near", "가까운점", 37.4985, 127.0276),
     Cinema("mid", "중간점", 37.52, 127.03), Cinema("busan", "부산점", 35.1, 129.0)),
    (), (),
)
PLACES = {"강남역": Place("강남역", 37.4979, 127.0276)}


def deps(table=SEQS, now=NOW, calls=None, places=PLACES):
    return fake_deps(HOME, seqs=lambda c, d, code: table.get(c, []) if code == "" else [],
                     places=places, now=now, calls=calls)


def test_estimate_travel():
    assert estimate_travel(0.5) == Travel("walk", 9, 9)
    assert estimate_travel(3) == Travel("car", 17, 52)  # 3×1.3=3.9km ÷ 20km/h = 12분 + 5


async def test_main_is_nearest_theater_earliest_then_later_options():
    calls = []
    r = await search_now("강남역", "", "", deps(calls=calls))
    main, *more = r
    assert (main.show.cinema.name, main.show.movie.name, main.show.start) == ("가까운점", "A", "13:20")
    assert main.in_minutes == 20 and main.travel.mode == "walk"
    # 시간이 빠듯할 때 고를 회차: 맨 앞보다 늦게 시작하는 것, 빠른 순. 못 가는 13:10·매진 14:00은 빠진다.
    assert [(p.show.cinema.name, p.show.start) for p in more] == [("가까운점", "13:40"), ("중간점", "13:50")]
    assert sorted(c[0] for c in calls) == ["far", "mid", "near"]  # 가까운 극장 3곳(20km 밖 부산점은 뺀다)


async def test_next_theater_when_nearest_has_nothing():
    r = await search_now("강남역", "", "", deps({"near": [s("13:05", "너무 빠름")], "mid": SEQS["mid"]}))
    assert [(p.show.cinema.name, p.show.start) for p in r] == [("중간점", "13:50")]


async def test_coords_skip_geocode():
    r = await search_now("현재 위치", "37.4979", "127.0276", deps(places={}))
    assert r and isinstance(r[0], NowPick)


async def test_fix_or_nothing():
    assert await search_now("", "", "", deps()) == Fix("place", "위치를 적거나 현재 위치로 채워 주세요.")
    assert await search_now("없는곳", "", "", deps()) == Fix("place", PLACE_NOT_FOUND)
    assert await search_now("강남역", "", "", deps(now=datetime(2026, 12, 22, 23, 50))) == []
