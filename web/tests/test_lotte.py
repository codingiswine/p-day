import httpx
import pytest
import respx

from pday.clients import lotte
from pday.models import Cinema, Movie, PlaySeq

# 실제 응답 구조를 따르되 값은 직접 만든 가짜다.
HOME = {
    "IsOK": "true",
    "Cinemas": {"Cinemas": {"Items": [
        {"DivisionCode": 2, "DetailDivisionCode": "0300", "CinemaID": 10, "CinemaNameKR": "가짜점", "Latitude": "35.1", "Longitude": "126.9"},
        {"DivisionCode": 1, "DetailDivisionCode": "0004", "CinemaID": 10, "CinemaNameKR": "가짜점", "Latitude": "35.1", "Longitude": "126.9"},
        {"DivisionCode": 1, "DetailDivisionCode": "0004", "CinemaID": 11, "CinemaNameKR": "좌표없음", "Latitude": "", "Longitude": ""},
    ]}},
    "Movies": {"Movies": {"Items": [
        {"RepresentationMovieCode": "77", "MovieNameKR": "가짜 영화"},
        {"RepresentationMovieCode": "AD", "MovieNameKR": "광고"},
    ]}},
    "MoviePlayDates": {"Items": {"Items": [{"PlayDate": "2026-12-22"}]}},
}


@pytest.fixture(autouse=True)
def _clear():
    lotte.clear_cache()


@respx.mock
async def test_home_dedupes_cinemas_and_caches():
    route = respx.post(lotte.URL).mock(return_value=httpx.Response(200, json=HOME))
    async with httpx.AsyncClient() as c:
        h = await lotte.get_home(c)
        await lotte.get_home(c)
    assert h.cinemas == (Cinema("1|0004|10", "가짜점", 35.1, 126.9),)
    assert h.movies == (Movie("77", "가짜 영화"),)
    assert h.dates == ("2026-12-22",)
    assert route.call_count == 1
    assert b"GetTicketingPageTOBE" in route.calls[0].request.read()


@respx.mock
async def test_play_seqs_sorted_by_start():
    respx.post(lotte.URL).mock(return_value=httpx.Response(200, json={"IsOK": "true", "PlaySeqs": {"Items": [
        {"StartTime": "19:20", "EndTime": "22:01", "ScreenNameKR": "9관", "BookingSeatCount": 41, "TotalSeatCount": 43},
        {"StartTime": "10:20", "EndTime": "13:01", "ScreenNameKR": "9관", "BookingSeatCount": 0, "TotalSeatCount": 43},
    ]}}))
    async with httpx.AsyncClient() as c:
        s = await lotte.get_play_seqs(c, "1|0004|10", "2026-12-22", "77")
    assert [x.start for x in s] == ["10:20", "19:20"]
    assert s[1] == PlaySeq("19:20", "22:01", "9관", 41, 43)


@respx.mock
async def test_all_movies_carry_movie():
    respx.post(lotte.URL).mock(return_value=httpx.Response(200, json={"IsOK": "true", "PlaySeqs": {"Items": [
        {"StartTime": "13:30", "EndTime": "15:30", "ScreenNameKR": "3관", "BookingSeatCount": 12, "TotalSeatCount": 40,
         "RepresentationMovieCode": "88", "MovieNameKR": "가짜 영화"},
    ]}}))
    async with httpx.AsyncClient() as c:
        s = await lotte.get_play_seqs(c, "1|0004|10", "2026-12-22", "")
    assert s[0].movie == Movie("88", "가짜 영화")


@respx.mock
async def test_error_response_raises():
    respx.post(lotte.URL).mock(return_value=httpx.Response(200, json={"IsOK": "false", "ResultMessage": "실패"}))
    async with httpx.AsyncClient() as c:
        with pytest.raises(lotte.LotteError, match="실패"):
            await lotte.get_play_seqs(c, "x", "d", "m")


def test_cinema_url_opens_that_theater():
    assert lotte.cinema_url(Cinema("1|0001|1004", "건대입구", 37.5, 127.0)) == (
        "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&detailDivisionCode=0001&cinemaID=1004"
    )


@respx.mock
async def test_play_seq_hall_and_grade():
    respx.post(lotte.URL).mock(return_value=httpx.Response(200, json={"IsOK": "true", "PlaySeqs": {"Items": [
        {"StartTime": "19:20", "EndTime": "22:01", "ScreenNameKR": "4관", "BookingSeatCount": 41, "TotalSeatCount": 43,
         "ScreenDivisionNameKR": "샤롯데", "ViewGradeNameKR": "12"},
    ]}}))
    async with httpx.AsyncClient() as c:
        s = await lotte.get_play_seqs(c, "1|0004|10", "2026-12-22", "77")
    assert (s[0].hall, s[0].grade) == ("샤롯데", "12")
