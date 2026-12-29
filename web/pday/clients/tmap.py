"""TMAP 경로. 받은 데이터는 약관상 24시간 넘게 보관하면 안 되므로 저장하지 않는다.
실패하면 None을 돌려주고, 화면은 카카오맵 길찾기 링크를 대신 보여 준다."""
import os
import re
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from ..geo import round_half_up

CAR_URL = "https://apis.openapi.sk.com/tmap/routes?version=1"
WALK_URL = "https://apis.openapi.sk.com/tmap/routes/pedestrian?version=1"
TRANSIT_URL = "https://apis.openapi.sk.com/transit/routes"


@dataclass(frozen=True)
class CarRoute:
    minutes: int
    km: float
    taxi_fare: int | None


@dataclass(frozen=True)
class WalkRoute:
    minutes: int
    km: float


@dataclass(frozen=True)
class TransitLeg:
    mode: str  # WALK, BUS, SUBWAY ...
    route: str | None
    seconds: int
    start: str | None = None  # 탄 곳(정류장·역). 도보는 "출발지"
    end: str | None = None  # 내린 곳. 마지막 도보는 "도착지"


@dataclass(frozen=True)
class TransitRoute:
    minutes: int
    transfers: int
    fare: int | None
    walk_minutes: int
    legs: tuple[TransitLeg, ...]


async def _post(client: httpx.AsyncClient, url: str, body: dict, key: str | None) -> dict | None:
    if not key:
        return None
    try:
        r = await client.post(url, json=body, headers={"appKey": key, "Accept": "application/json"}, timeout=10)
        return r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


def _ends(a, b) -> dict:
    return {"startX": str(a.lng), "startY": str(a.lat), "endX": str(b.lng), "endY": str(b.lat)}


def _num(x) -> float:
    """TMAP 숫자 칸. 화면이 innerHTML로 그리므로 숫자가 아니면 버린다(ValueError)."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise ValueError(x)
    return x


def _opt(x) -> int | None:
    """요금처럼 없거나 0일 수 있는 칸. 0은 "정보 없음"으로 본다."""
    return int(_num(x)) or None if x is not None else None


def _mins(seconds) -> int:
    return max(1, round_half_up(_num(seconds) / 60))


_BAD = (KeyError, TypeError, ValueError, AttributeError)


def _props(d: dict | None) -> dict | None:
    feats = (d or {}).get("features") or []
    return feats[0].get("properties") if feats else None


async def car_route(client: httpx.AsyncClient, a, b) -> CarRoute | None:
    p = _props(await _post(client, CAR_URL, {**_ends(a, b), "totalValue": 2}, os.environ.get("TMAP_APP_KEY")))
    try:
        return CarRoute(_mins(p["totalTime"]), _num(p["totalDistance"]) / 1000, _opt(p.get("taxiFare"))) if p else None
    except _BAD:
        return None


async def walk_route(client: httpx.AsyncClient, a, b) -> WalkRoute | None:
    body = {**_ends(a, b), "startName": "출발", "endName": "도착"}
    p = _props(await _post(client, WALK_URL, body, os.environ.get("TMAP_APP_KEY")))
    try:
        return WalkRoute(_mins(p["totalTime"]), _num(p["totalDistance"]) / 1000) if p else None
    except _BAD:
        return None


async def transit_routes(client: httpx.AsyncClient, a, b) -> tuple[TransitRoute, ...] | None:
    """무료 한도가 하루 10건이라 "가는 길 보기"를 눌렀을 때만 부른다."""
    key = os.environ.get("TMAP_TRANSIT_APP_KEY") or os.environ.get("TMAP_APP_KEY")
    d = await _post(client, TRANSIT_URL, {**_ends(a, b), "count": 3, "format": "json"}, key)
    its = (((d or {}).get("metaData") or {}).get("plan") or {}).get("itineraries")
    if not isinstance(its, list):
        return None
    try:
        return tuple(
            TransitRoute(
                _mins(it["totalTime"]),
                int(_num(it.get("transferCount") or 0)),
                # 지하철이 섞인 경로는 요금이 0으로 온다. 0원으로 보여 주지 않는다.
                _opt(((it.get("fare") or {}).get("regular") or {}).get("totalFare")),
                round_half_up(_num(it.get("totalWalkTime") or 0) / 60),
                tuple(
                    TransitLeg(l["mode"], l.get("route"), l.get("sectionTime") or 0,
                               (l.get("start") or {}).get("name"), (l.get("end") or {}).get("name"))
                    for l in it.get("legs") or []
                ),
            )
            for it in its[:3]
        )
    except _BAD:
        return None


_MODE = {"WALK": "도보", "BUS": "버스", "SUBWAY": "지하철", "EXPRESSBUS": "고속버스", "TRAIN": "기차"}


def _took(seconds: int) -> str:
    return "1분 미만" if seconds < 60 else f"{round_half_up(seconds / 60)}분"


def _place(name: str | None, mode: str) -> str:
    name = name or ""
    if mode == "SUBWAY":
        return name if name.endswith("역") else f"{name}역"
    if mode in ("BUS", "EXPRESSBUS"):
        return f"{name} 정류장"
    return name


def _vehicle(leg: TransitLeg) -> str:
    line = re.sub(r"^[^:]*:", "", leg.route or "")  # "간선:09" → "09"
    if leg.mode in ("BUS", "EXPRESSBUS"):
        return f"{line}번 버스" if line else "버스"
    return f"{_MODE.get(leg.mode, leg.mode)} {line}".strip()  # "지하철 광주1호선"


def describe(legs: tuple[TransitLeg, ...], dest: str) -> list[str]:
    """구간을 사람이 따라갈 수 있는 단계로 바꾼다.
    "도보 4분 → 금남로4가역 정류장", "금남로4가역 정류장에서 09번 버스 승차 → 광주버스종합터미널 정류장 하차 (12분)", "도보 9분 → 롯데시네마 수완(아울렛)".
    TMAP 응답에 출구 번호는 없어서 적지 않는다."""
    out: list[str] = []
    for i, leg in enumerate(legs):
        nxt = legs[i + 1] if i + 1 < len(legs) else None
        if leg.mode == "WALK":
            if leg.seconds == 0:  # 같은 정류장에서 갈아탈 때 TMAP이 넣는 0초 도보
                continue
            to = dest if nxt is None else _place(nxt.start or leg.end, nxt.mode)
            out.append(f"도보 {_took(leg.seconds)} → {to}")
        else:
            out.append(f"{_place(leg.start, leg.mode)}에서 {_vehicle(leg)} 승차 → {_place(leg.end, leg.mode)} 하차 ({_took(leg.seconds)})")
    return out


def kakao_map_url(name: str, p) -> str:
    """키도 한도도 없는 대체 길. 카카오맵이 출발지를 현재 위치로 잡는다."""
    return f"https://map.kakao.com/link/to/{quote(name, safe='')},{p.lat},{p.lng}"
