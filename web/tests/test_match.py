from pday.match import match_movie, movie_key
from pday.models import Movie

MOVIES = (
    Movie("1", "듄: 파트 3"),
    Movie("2", "어벤져스: 둠스데이"),
    Movie("3", "(인피니티비전)어벤져스: 둠스데이"),
    Movie("4", "극장판 짱구는 못말려: 나의 요괴 바캉스"),
    Movie("5", "극장판 치이카와: 인어 섬의 비밀"),
)


def test_dune3():
    assert match_movie("듄3", MOVIES).movie == MOVIES[0]


def test_ignores_spaces_and_punctuation():
    assert match_movie("듄 파트3", MOVIES).movie == MOVIES[0]


def test_special_hall_falls_back_to_plain():
    assert match_movie("어벤져스", MOVIES).movie == MOVIES[1]


def test_partial_name_if_unique():
    assert match_movie("짱구", MOVIES).movie == MOVIES[3]


def test_several_hits_give_candidates():
    r = match_movie("극장판", MOVIES)
    assert r.movie is None
    assert [m.code for m in r.candidates] == ["4", "5"]


def test_unknown_gives_nothing():
    r = match_movie("없는영화", MOVIES)
    assert r.movie is None and r.candidates == ()


def test_movie_key_merges_special_hall():
    assert movie_key("(인피니티비전)어벤져스: 둠스데이") == movie_key("어벤져스: 둠스데이")
