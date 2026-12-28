from datetime import datetime

from pday.models import Ambiguous, Cinema, LotteHome, Movie, Place, PlaySeq, Point
from pday.search import PLACE_NOT_FOUND, Ask, Fix, Found, Query, find, search_form
from pday.when import TimeRange
from tests.fakes import fake_deps

MOVIES = (
    Movie("101", "어벤져스: 둠스데이"), Movie("102", "짱구"), Movie("103", "앵그리버드 3"),
    Movie("104", "듄: 파트 3"), Movie("105", "극장판 A"), Movie("106", "극장판 B"),
)
HOME = LotteHome(
    (Cinema("g", "건대입구", 37.5404, 127.0700), Cinema("s", "서면", 35.1577, 129.0596)),
    MOVIES,
    ("2026-12-22", "2026-12-23"),
)
PLACES = {
    "건대": Place("건대입구역", 37.5405, 127.0695),
    "서면": Place("서면역", 35.1578, 129.0597),
    "제주": Place("제주", 33.5, 126.5),
    "충장로": Ambiguous(("경기 고양시 덕양구 충장로", "전남광주통합특별시 동구 충장로")),
}
M = {m.code: m for m in MOVIES}


def seq(code, start, screen="1관"):
    return PlaySeq(start, "23:00", screen, 20, 40, M[code])


SEQS = {
    ("g", "2026-12-22"): [seq("101", "12:10", "5관"), seq("102", "12:30", "10관"), seq("103", "12:35", "7관"),
                          seq("101", "12:40", "2관"), seq("104", "19:20", "3관")],
    ("s", "2026-12-22"): [seq("101", "13:00")],
    ("s", "2026-12-23"): [seq("101", "21:30")],
}


def seqs(cinema_id, date, code):
    rows = SEQS.get((cinema_id, date), [])
    if not code:
        return rows
    return [PlaySeq(r.start, r.end, r.screen, r.seats_left, r.total_seats) for r in rows if r.movie.code == code]


def deps(now=datetime(2026, 12, 22, 9, 0), **kw):
    return fake_deps(HOME, seqs=seqs, places=PLACES, now=now, **kw)


def q(**kw):
    return Query(**{"day": "오늘", "time": "12시", "place": "건대", **kw})


def picks(r):
    assert isinstance(r, Found), r
    return [(p.movie.code, p.start) for p in r.picks]


async def test_no_movie_gives_three_movies():
    assert picks(await search_form(q(), deps())) == [("101", "12:10"), ("102", "12:30"), ("103", "12:35")]


async def test_movie_given_gives_its_showings():
    assert picks(await search_form(q(movie="둠스데이"), deps())) == [("101", "12:10"), ("101", "12:40")]


async def test_fix_order_and_messages():
    d = deps()
    assert (await search_form(q(time=""), d)).field == "time"
    assert (await search_form(q(place=""), d)).field == "place"
    assert (await search_form(q(day="언젠가"), d)).field == "day"
    assert (await search_form(q(time="아무때나"), d)).field == "time"
    assert await search_form(q(movie="극장판"), d) == Fix("movie", "어떤 영화인가요?", ("극장판 A", "극장판 B"))
    assert await search_form(q(movie="타이타닉"), d) == Fix("movie", "지금 롯데시네마에서 상영하는 영화 중에 찾지 못했어요.")
    assert await search_form(q(place="없는곳"), d) == Fix("place", PLACE_NOT_FOUND)
    r = await search_form(q(day="12월 31일"), d)
    assert r.field == "day" and "2026-12-22부터 2026-12-23까지" in r.message


async def test_relax_to_rest_of_day():
    r = await search_form(q(movie="듄", time="오후 3시~4시"), deps())
    assert picks(r) == [("104", "19:20")]
    assert r.note == "15:00~16:00에는 맞는 회차가 없어서 그날 남은 회차를 보여 드려요."


async def test_next_day_when_that_day_has_nothing_left():
    r = await search_form(q(movie="둠스데이", time="저녁 9시", place="서면"), deps())
    assert [(p.date, p.start) for p in r.picks] == [("2026-12-23", "21:30")]
    assert r.note == "12월 22일에는 남은 회차가 없어서 다음 날인 12월 23일 회차를 보여 드려요."


async def test_nothing_when_no_later_bookable_day():
    r = await search_form(q(movie="둠스데이", day="내일", time="밤 11시", place="서면"), deps())
    assert r.picks == () and r.note is None


async def test_several_places():
    r = await find(Ask(("2026-12-22",), TimeRange(13 * 60), ("건대", "서면"), movie="둠스데이"), deps())
    assert [(p.cinema.name, p.start) for p in r.picks] == [("서면", "13:00")]


async def test_today_starts_from_now():
    r = await search_form(q(), deps(now=datetime(2026, 12, 22, 12, 20)))
    assert picks(r) == [("102", "12:30"), ("103", "12:35"), ("101", "12:40")]


async def test_current_location_skips_geocode():
    r = await search_form(q(place="현재 위치", lat="37.5405", lng="127.0695"), fake_deps(HOME, seqs=seqs, places={}))
    assert isinstance(r, Found) and r.origin == Point(37.5405, 127.0695)


async def test_no_cinema_within_20km():
    r = await search_form(q(place="제주"), deps())
    assert r.picks == () and r.note == "20km 안에 롯데시네마가 없어요. 위치를 바꿔 보세요."


async def test_cinema_error_is_skipped():
    def broken(cinema_id, date, code):
        raise RuntimeError("down")
    r = await search_form(q(), fake_deps(HOME, seqs=broken, places=PLACES, now=datetime(2026, 12, 22, 9, 0)))
    assert r.picks == ()


async def test_ambiguous_place_asks_which_region():
    assert await search_form(q(place="충장로"), deps()) == Fix(
        "place", "같은 이름이 여러 지역에 있어요. 어느 충장로인가요? 목록에 없으면 \"광주 충장로\"처럼 지역 이름을 붙여 적어 주세요.",
        ("경기 고양시 덕양구 충장로", "전남광주통합특별시 동구 충장로"))


async def test_blank_day_means_today():
    assert picks(await search_form(q(day=""), deps())) == picks(await search_form(q(), deps()))
    r = await find(Ask((), TimeRange(12 * 60), ("건대",)), deps())
    assert {p.date for p in r.picks} == {"2026-12-22"}


async def test_today_skips_showings_you_cannot_reach():
    # 12:05에 건대입구역에서 검색: 걸어서 1분 + 자리에 앉을 여유 5분 → 12:11 전에 시작하는 12:10 회차는 못 봄
    r = await search_form(q(movie="둠스데이"), deps(now=datetime(2026, 12, 22, 12, 5)))
    assert picks(r) == [("101", "12:40")]


async def test_special_hall_title_showings_are_included():
    # 롯데는 "(인피니티비전)어벤져스: 둠스데이"를 다른 영화 코드로 둔다. 같은 영화로 보고 함께 조회한다.
    special = Movie("201", "(인피니티비전)어벤져스: 둠스데이")
    home = LotteHome(HOME.cinemas, MOVIES + (special,), HOME.dates)
    rows = {("g", "101"): [PlaySeq("12:40", "23:00", "2관", 20, 40)], ("g", "201"): [PlaySeq("12:15", "23:00", "수퍼플렉스", 20, 40)]}
    d = fake_deps(home, seqs=lambda c, day, code: rows.get((c, code), []), places=PLACES, now=datetime(2026, 12, 22, 9, 0))
    r = await search_form(q(movie="둠스데이"), d)
    assert [(p.movie.name, p.start) for p in r.picks] == [("(인피니티비전)어벤져스: 둠스데이", "12:15"), ("어벤져스: 둠스데이", "12:40")]


def ring(n):
    """건대입구역에서 북쪽으로 1km 간격 극장 n곳: c1(가장 가까움) … cn."""
    return tuple(Cinema(f"c{i}", f"극장{i}", 37.5405 + i * 0.009, 127.0695) for i in range(1, n + 1))


async def test_widens_to_20km_only_when_nearest_five_have_nothing():
    home = LotteHome(ring(7), MOVIES, HOME.dates)
    rows = {"c7": [PlaySeq("19:20", "23:00", "1관", 20, 40)]}  # 7번째로 가까운 극장에만 회차
    d = fake_deps(home, seqs=lambda c, day, code: rows.get(c, []), places=PLACES, now=datetime(2026, 12, 22, 9, 0))
    r = await search_form(q(movie="듄", time="19시"), d)
    assert [(p.cinema.id, p.start) for p in r.picks] == [("c7", "19:20")]
    assert r.note == "가까운 5곳에는 맞는 회차가 없어서 20km 안 극장까지 찾았어요."


async def test_does_not_widen_when_nearest_five_have_a_showing():
    home = LotteHome(ring(7), MOVIES, HOME.dates)
    rows = {"c5": [PlaySeq("19:50", "23:00", "1관", 20, 40)], "c7": [PlaySeq("19:20", "23:00", "1관", 20, 40)]}
    calls = []

    def seqs(c, day, code):
        calls.append(c)
        return rows.get(c, [])

    d = fake_deps(home, seqs=seqs, places=PLACES, now=datetime(2026, 12, 22, 9, 0))
    r = await search_form(q(movie="듄", time="19시"), d)
    assert [(p.cinema.id, p.start) for p in r.picks] == [("c5", "19:50")]
    assert "c6" not in calls and "c7" not in calls
