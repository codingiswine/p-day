"""실제 롯데시네마 응답 점검. 공식 API가 아니라 웹사이트가 쓰는 공개 조회 주소라 구조가 말없이 바뀔 수 있다.
평소 테스트에서는 건너뛰고, GitHub Actions가 매일 LOTTE_LIVE=1로 돌린다(.github/workflows/lotte.yml).
요청은 3번(지점·영화 목록, 회차, 지점 상세 페이지). 키가 필요 없다."""
import os
import re

import httpx
import pytest

from pday.clients import lotte

pytestmark = pytest.mark.skipif(not os.environ.get("LOTTE_LIVE"), reason="실제 롯데 응답 점검은 LOTTE_LIVE=1일 때만")

# 앱이 읽는 필드. 하나라도 빠지면 조용히 틀린 결과가 나온다.
CINEMA_KEYS = {"DivisionCode", "DetailDivisionCode", "CinemaID", "CinemaNameKR", "Latitude", "Longitude"}
MOVIE_KEYS = {"RepresentationMovieCode", "MovieNameKR", "BookingRate", "ReleaseDate"}
SEQ_KEYS = {"StartTime", "EndTime", "ScreenNameKR", "BookingSeatCount", "TotalSeatCount",
            "RepresentationMovieCode", "MovieNameKR", "ScreenDivisionNameKR", "ViewGradeNameKR"}
CLOCK = re.compile(r"^\d{2}:\d{2}$")  # 자정을 넘기면 "25:10"


def missing(items: list[dict], keys: set[str]) -> set[str]:
    return keys - set(items[0]) if items else keys


async def test_lotte_response_shape():
    lotte.clear_cache()
    async with httpx.AsyncClient() as c:
        raw = await lotte._post(c, "GetTicketingPageTOBE", {"memberOnNo": "0"})
        assert not missing(raw["Cinemas"]["Cinemas"]["Items"], CINEMA_KEYS)
        assert not missing(raw["Movies"]["Movies"]["Items"], MOVIE_KEYS)

        home = await lotte.get_home(c)
        assert len(home.cinemas) >= 100, len(home.cinemas)  # 2026-12 기준 134곳
        assert home.movies and len(home.dates) >= 2

        # 회차가 가장 많은 편인 월드타워의 오늘(없으면 내일) 전체 영화 회차
        tower = next(x for x in home.cinemas if x.name == "월드타워")
        for day in home.dates[:2]:
            seqs = await lotte._post(c, "GetPlaySequence", {"playDate": day, "cinemaID": tower.id, "representationMovieCode": ""})
            items = (seqs.get("PlaySeqs") or {}).get("Items") or []
            if items:
                break
        assert items, "월드타워 오늘·내일 회차가 비었다"
        assert not missing(items, SEQ_KEYS)
        assert all(CLOCK.match(s["StartTime"]) and CLOCK.match(s["EndTime"]) for s in items)
        assert all(int(s["TotalSeatCount"]) > 0 for s in items)

        # "좌석 고르기"가 여는 지점 상세 페이지
        page = await c.get(lotte.cinema_url(tower), headers={"User-Agent": "Mozilla/5.0"}, timeout=10, follow_redirects=True)
        assert page.status_code == 200
