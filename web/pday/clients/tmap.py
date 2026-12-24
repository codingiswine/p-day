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


def _mins(seconds: float) -> int:
    return max(1, round_half_up(seconds / 60))


def _props(d: dict | None) -> dict | None:
    feats = (d or {}).get("features") or []
    return feats[0].get("properties") if feats else None


async def car_route(client: httpx.AsyncClient, a, b) -> CarRoute | None:
    p = _props(await _post(client, CAR_URL, {**_ends(a, b), "totalValue": 2}, os.environ.get("TMAP_APP_KEY")))
    if not p:
        return None
    return CarRoute(_mins(p["totalTime"]), p["totalDistance"] / 1000, p.get("taxiFare") or None)


async def walk_route(client: httpx.AsyncClient, a, b) -> WalkRoute | None:
    body = {**_ends(a, b), "startName": "출발", "endName": "도착"}
    p = _props(await _post(client, WALK_URL, body, os.environ.get("TMAP_APP_KEY")))
    if not p:
        return None
    return WalkRoute(_mins(p["totalTime"]), p["totalDistance"] / 1000)


async def transit_routes(client: httpx.AsyncClient, a, b) -> tuple[TransitRoute, ...] | None:
    """무료 한도가 하루 10건이라 "가는 길 보기"를 눌렀을 때만 부른다."""
    key = os.environ.get("TMAP_TRANSIT_APP_KEY") or os.environ.get("TMAP_APP_KEY")
    d = await _post(client, TRANSIT_URL, {**_ends(a, b), "count": 3, "format": "json"}, key)
    its = (((d or {}).get("metaData") or {}).get("plan") or {}).get("itineraries")
    if not isinstance(its, list):
        return None
    return tuple(
        TransitRoute(
            _mins(it["totalTime"]),
            it.get("transferCount") or 0,
            # 지하철이 섞인 경로는 요금이 0으로 온다. 0원으로 보여 주지 않는다.
            ((it.get("fare") or {}).get("regular") or {}).get("totalFare") or None,
            round_half_up((it.get("totalWalkTime") or 0) / 60),
            tuple(TransitLeg(l["mode"], l.get("route"), l.get("sectionTime") or 0) for l in it.get("legs") or []),
        )
        for it in its[:3]
    )


_MODE = {"WALK": "도보", "BUS": "버스", "SUBWAY": "지하철", "EXPRESSBUS": "고속버스", "TRAIN": "기차"}


def format_leg(leg: TransitLeg) -> str:
    """"버스 간선:송정98 19분" → "버스 송정98 19분", 1분 안이면 "도보 1분 미만"."""
    route = f" {re.sub(r'^[^:]*:', '', leg.route)}" if leg.route else ""
    t = "1분 미만" if leg.seconds < 60 else f"{round_half_up(leg.seconds / 60)}분"
    return f"{_MODE.get(leg.mode, leg.mode)}{route} {t}"


def kakao_map_url(name: str, p) -> str:
    """키도 한도도 없는 대체 길. 카카오맵이 출발지를 현재 위치로 잡는다."""
    return f"https://map.kakao.com/link/to/{quote(name, safe='')},{p.lat},{p.lng}"
