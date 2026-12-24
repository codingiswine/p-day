from pday.models import Cinema, Movie
from pday.rules import Show, pick, take

GUN = Cinema("g", "건대입구", 37.54, 127.07)
FAR = Cinema("f", "먼점", 37.60, 127.10)


def show(code, name, start, screen="1관", seats=10, cinema=GUN, km=0.5):
    return Show("2026-12-26", cinema, km, Movie(code, name), start, screen, seats)


DOOMS = "어벤져스: 둠스데이"
EXAMPLE = [
    show("101", DOOMS, "12:10", "5관"),
    show("101", DOOMS, "12:40", "2관"),
    show("103", "앵그리버드 3", "12:35", "7관"),
    show("102", "짱구", "12:30", "10관"),
]
NOON = 12 * 60


def names(picks):
    return [(p.movie.name, p.start) for p in picks]


def test_spec_example_widens_to_60_minutes_one_per_movie():
    # 30분 안은 둠스데이 12:10·짱구 12:30 두 개라 60분으로 넓힌다. 둠스데이 2관 12:40은 같은 영화라 빠진다.
    assert names(pick(EXAMPLE, NOON, one_per_movie=True)) == [(DOOMS, "12:10"), ("짱구", "12:30"), ("앵그리버드 3", "12:35")]


def test_stops_at_30_minutes_when_three_found():
    more = EXAMPLE + [show("104", "듄", "12:20")]
    assert names(pick(more, NOON, one_per_movie=True)) == [(DOOMS, "12:10"), ("듄", "12:20"), ("짱구", "12:30")]


def test_movie_given_keeps_every_showing():
    dooms = [s for s in EXAMPLE if s.movie.code == "101"]
    assert [p.start for p in pick(dooms, NOON, one_per_movie=False)] == ["12:10", "12:40"]


def test_sold_out_and_before_start_are_skipped():
    shows = [show("1", "A", "11:50"), show("2", "B", "12:05", seats=0), show("3", "C", "12:15")]
    assert names(pick(shows, NOON, one_per_movie=True)) == [("C", "12:15")]


def test_end_given_uses_that_range_only():
    assert names(pick(EXAMPLE, NOON, 12 * 60 + 20, one_per_movie=True)) == [(DOOMS, "12:10")]


def test_special_hall_is_the_same_movie():
    shows = [show("101", DOOMS, "12:10"), show("201", "(IMAX)" + DOOMS, "12:15"), show("102", "짱구", "12:20")]
    assert names(pick(shows, NOON, one_per_movie=True)) == [(DOOMS, "12:10"), ("짱구", "12:20")]


def test_same_start_prefers_nearer_theater():
    shows = [show("1", "A", "12:10", cinema=FAR, km=3.0), show("1", "A", "12:10", cinema=GUN, km=1.0)]
    assert pick(shows, NOON, one_per_movie=True)[0].cinema == GUN


def test_take_dedupes_and_caps():
    shows = [show("1", "A", "12:10"), show("1", "A", "12:20"), show("2", "B", "12:30"), show("3", "C", "12:40"), show("4", "D", "12:50")]
    assert names(take(shows, True, 3)) == [("A", "12:10"), ("B", "12:30"), ("C", "12:40")]


def test_widens_to_120_minutes_when_60_is_not_enough():
    # 21:00 입력. 60분 안은 21:20·21:45 두 개라 120분으로 넓혀 22:20도 넣는다. 23:30은 120분 밖.
    shows = [show("1", "A", "21:20", km=6.0), show("2", "B", "21:45", km=7.8), show("3", "C", "22:20", km=5.8), show("4", "D", "23:30", km=5.0)]
    assert [s.start for s in pick(shows, 21 * 60, one_per_movie=True)] == ["21:20", "21:45", "22:20"]
