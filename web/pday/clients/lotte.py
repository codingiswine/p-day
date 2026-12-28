"""롯데시네마 웹사이트가 쓰는 공개 조회 주소. robots.txt가 허용한다(2026-12-22 확인).
받은 데이터는 저장하지 않고 메모리에만 잠깐 둔다."""
import json
import time
from datetime import date
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import httpx

from ..models import Cinema, LotteHome, Movie, PlaySeq

URL = "https://www.lottecinema.co.kr/LCWS/Ticketing/TicketingData.aspx"
HOME_TTL = 60 * 60
SEQ_TTL = 5 * 60


class LotteError(RuntimeError):
    pass


_cache: dict[str, tuple[float, Any]] = {}


def clear_cache() -> None:
    _cache.clear()


async def _cached(key: str, ttl: float, load: Callable[[], Awaitable[Any]]) -> Any:
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    value = await load()
    _cache[key] = (time.monotonic(), value)
    return value


async def _post(client: httpx.AsyncClient, method: str, extra: dict[str, str]) -> dict:
    param = {"MethodName": method, "channelType": "HO", "osType": "W", "osVersion": "Mozilla/5.0", **extra}
    r = await client.post(
        URL,
        files={"paramList": (None, json.dumps(param, ensure_ascii=False))},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=10,
    )
    if r.status_code != 200:
        raise LotteError(f"롯데시네마 응답 {r.status_code}")
    d = r.json()
    if d.get("IsOK") not in ("true", True):
        raise LotteError(f"롯데시네마 오류: {d.get('ResultMessage') or ''}")
    return d


async def get_home(client: httpx.AsyncClient) -> LotteHome:
    async def load() -> LotteHome:
        d = await _post(client, "GetTicketingPageTOBE", {"memberOnNo": "0"})
        seen: set[int] = set()
        cinemas: list[Cinema] = []
        # 같은 지점이 지역 목록(DivisionCode 1)과 특별관 목록(2)에 두 번 나온다. 지역 목록 쪽을 쓴다.
        for c in sorted(d["Cinemas"]["Cinemas"]["Items"], key=lambda c: c["DivisionCode"]):
            if c["CinemaID"] in seen or not c.get("Latitude"):
                continue
            seen.add(c["CinemaID"])
            cinemas.append(Cinema(
                f'{c["DivisionCode"]}|{c["DetailDivisionCode"]}|{c["CinemaID"]}',
                c["CinemaNameKR"], float(c["Latitude"]), float(c["Longitude"]),
            ))
        # 개봉한 영화 먼저, 그 안에서 예매율 높은 순. 롯데 목록 순서는 예매율 순이 아니고,
        # 개봉 전 영화가 사전 예매로 예매율 1위일 수 있다(2026-12-28: 1월 13일 개봉작이 1위).
        today = date.today().isoformat()

        def order(m: dict) -> tuple[bool, float]:
            return (str(m.get("ReleaseDate") or "")[:10] > today, -float(m.get("BookingRate") or 0))

        movies = tuple(
            Movie(str(m["RepresentationMovieCode"]), m["MovieNameKR"])
            for m in sorted(d["Movies"]["Movies"]["Items"], key=order)
            if m["RepresentationMovieCode"] != "AD"
        )
        dates = tuple(str(x["PlayDate"])[:10] for x in d["MoviePlayDates"]["Items"]["Items"])
        return LotteHome(tuple(cinemas), movies, dates)

    return await _cached("home", HOME_TTL, load)


async def get_play_seqs(client: httpx.AsyncClient, cinema_id: str, date: str, movie_code: str) -> tuple[PlaySeq, ...]:
    """movie_code가 비면 지점의 모든 영화를 받고, 회차마다 movie를 채운다."""
    async def load() -> tuple[PlaySeq, ...]:
        d = await _post(client, "GetPlaySequence", {"playDate": date, "cinemaID": cinema_id, "representationMovieCode": movie_code})
        items = (d.get("PlaySeqs") or {}).get("Items") or []
        seqs = [
            PlaySeq(
                s["StartTime"], s["EndTime"], s["ScreenNameKR"], int(s["BookingSeatCount"]), int(s["TotalSeatCount"]),
                None if movie_code else Movie(str(s["RepresentationMovieCode"]), s["MovieNameKR"]),
                s.get("ScreenDivisionNameKR") or "", str(s.get("ViewGradeNameKR") or ""),
            )
            for s in items
        ]
        return tuple(sorted(seqs, key=lambda s: s.start))

    return await _cached(f"seq:{cinema_id}:{date}:{movie_code}", SEQ_TTL, load)


def cinema_url(cinema: Cinema) -> str:
    """롯데시네마의 지점 상세 페이지(그 극장의 상영시간표). 회차를 누르면 그 극장·회차의 좌석 선택으로 바로 넘어간다.
    예매 페이지(/NLCHS/Ticketing)는 지점을 주소로 받는 경로가 네이버 제휴용뿐이라, 그대로 열면 다른 지점이 골라져 있다."""
    division, detail, cinema_id = cinema.id.split("|")
    return (
        "https://www.lottecinema.co.kr/NLCHS/Cinema/Detail"
        f"?divisionCode={quote(division, safe='')}&detailDivisionCode={quote(detail, safe='')}&cinemaID={quote(cinema_id, safe='')}"
    )
