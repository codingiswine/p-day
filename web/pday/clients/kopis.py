"""KOPIS(공연예술통합전산망) Open API. 목록 → 상세 → 시설 순서로 받는다.
이용 조건(2026-12-30 확인): 1초에 20회 조회하면 중지, 출처 표시 필수, 하루 최대 사용량 있음(수치는 안 나와 있음)."""
import asyncio
import logging
import os
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from ..models import Performance, Venue

URL = "https://kopis.or.kr/openApi/restful"  # www는 301로 넘긴다. 키가 주소에 있어 넘겨진 곳을 따라가지 않는다
SOURCE = "(재)예술경영지원센터 공연예술통합전산망(www.kopis.or.kr)"
PAGE = 100  # 한 번에 받을 수 있는 최대 건수
MAX_PAGES = 20
PARALLEL = 4
GAP = 0.1  # 요청 시작 간격(초). 초당 최대 10회로 제한(20회)의 절반만 쓴다
MAX_BYTES = 5_000_000
MAX_FAIL = 0.1  # 상세·시설을 이만큼 넘게 못 받으면 그날 것으로 쓰지 않는다

# 키가 주소에 들어간다. httpx는 INFO에서 주소를 통째로 남기므로 막는다.
logging.getLogger("httpx").setLevel(logging.WARNING)


class KopisError(RuntimeError):
    """메시지에 요청 주소(키 포함)를 넣지 않는다."""


def parse(body: bytes) -> list[ET.Element]:
    if len(body) > MAX_BYTES or b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        raise KopisError("받을 수 없는 응답")
    try:
        rows = ET.fromstring(body).findall("db")
    except ET.ParseError:
        raise KopisError("XML이 아닌 응답") from None
    # 키가 틀려도 HTTP 200에 returncode로 온다.
    code = rows[0].findtext("returncode") if rows else None
    if code and code != "00":
        if code == "04":  # 결과 없음
            return []
        raise KopisError(f"KOPIS 오류 {code}")
    return rows


def _text(row: ET.Element, tag: str) -> str:
    return (row.findtext(tag) or "").strip()


def _day(text: str) -> str:
    return text.replace(".", "-")


def to_venue(row: ET.Element) -> Venue | None:
    try:
        lat, lng = float(_text(row, "la")), float(_text(row, "lo"))
    except ValueError:
        return None
    if not (33 < lat < 39 and 124 < lng < 132):  # 0,0처럼 잘못 들어간 좌표
        return None
    return Venue(_text(row, "mt10id"), _text(row, "fcltynm"), lat, lng)


def to_links(row: ET.Element) -> tuple[tuple[str, str], ...]:
    out = []
    for r in row.iter("relate"):
        url = _text(r, "relateurl")
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        if parts.scheme in ("http", "https") and parts.hostname:
            out.append((_text(r, "relatenm") or "예매처", url))
    return tuple(out)


def to_performance(row: ET.Element, venue: Venue) -> Performance:
    return Performance(
        _text(row, "mt20id"), _text(row, "prfnm"), _text(row, "genrenm"), venue,
        _day(_text(row, "prfpdfrom")), _day(_text(row, "prfpdto")), _text(row, "dtguidance"),
        _text(row, "prfruntime"), _text(row, "pcseguidance"), _text(row, "prfage"), to_links(row),
    )


async def fetch(client: httpx.AsyncClient, first: str, last: str, known: dict[str, Venue],
                allow: Callable[[], bool], gap: float = GAP) -> tuple[Performance, ...]:
    """first~last("YYYY-MM-DD")에 걸리는 전국 공연(어린이 공연 제외). known에 있는 공연장은 다시 묻지 않는다."""
    key = os.environ.get("KOPIS_API_KEY") or ""
    slots, turn = asyncio.Semaphore(PARALLEL), asyncio.Lock()
    last_start = 0.0

    async def get(path: str, **params) -> list[ET.Element]:
        nonlocal last_start
        async with slots:
            async with turn:
                await asyncio.sleep(max(0.0, last_start + gap - time.monotonic()))
                last_start = time.monotonic()
            if not allow():
                raise KopisError("하루 호출 상한")
            try:
                # 기본 User-Agent는 KOPIS가 400으로 막는다.
                r = await client.get(f"{URL}/{path}", params={"service": key, **params},
                                     headers={"User-Agent": "generic-client/1.0"}, timeout=15)
            except httpx.HTTPError as e:
                raise KopisError(type(e).__name__) from None
        if r.status_code != 200:
            raise KopisError(f"HTTP {r.status_code}")
        return parse(r.content)

    async def get_all(paths: list[str]) -> list[ET.Element]:
        got = await asyncio.gather(*(get(p) for p in paths), return_exceptions=True)
        for e in got:
            if isinstance(e, BaseException) and not isinstance(e, KopisError):
                raise e
        rows = [x[0] for x in got if not isinstance(x, BaseException) and x]
        if len(paths) - len(rows) > len(paths) * MAX_FAIL:
            raise KopisError(f"{len(paths)}건 중 {len(paths) - len(rows)}건 실패")
        return rows

    ids: dict[str, None] = {}
    for page in range(1, MAX_PAGES + 1):
        rows = await get("pblprfr", stdate=first.replace("-", ""), eddate=last.replace("-", ""), cpage=page, rows=PAGE)
        ids.update((_text(r, "mt20id"), None) for r in rows)
        if len(rows) < PAGE:
            break
    # 어린이 공연은 뺀다. 관람 연령으로 거르면 난타("12개월 이상")처럼 어른도 보는 공연까지 빠져서 KOPIS의 아동 표시만 쓴다.
    details = [d for d in await get_all([f"pblprfr/{i}" for i in ids]) if _text(d, "child") != "Y"]
    missing = {_text(d, "mt10id") for d in details} - known.keys() - {""}
    venues = {**known, **{v.id: v for r in await get_all([f"prfplc/{i}" for i in sorted(missing)]) if (v := to_venue(r))}}
    out = tuple(to_performance(d, venues[v]) for d in details if (v := _text(d, "mt10id")) in venues)
    return out
