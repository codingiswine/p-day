import os

import httpx

from ..models import Ambiguous, Place

URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
ADDRESS_URL = "https://dapi.kakao.com/v2/local/search/address.json"
ADDRESS_PAGES = 3  # 30개씩. "충장로"는 84건이라 광주가 3쪽째에야 나온다
MAX_OPTIONS = 5


def _key() -> str:
    key = os.environ.get("KAKAO_REST_API_KEY")
    if not key:
        raise RuntimeError("KAKAO_REST_API_KEY가 없습니다.")
    return key


async def _get(client: httpx.AsyncClient, url: str, params: dict) -> dict:
    r = await client.get(url, params=params, headers={"Authorization": f"KakaoAK {_key()}"}, timeout=8)
    r.raise_for_status()
    return r.json()


async def geocode(client: httpx.AsyncClient, text: str) -> Place | Ambiguous | None:
    """위치 글자 → 좌표.
    먼저 주소로 찾는다. 길·동 이름이 여러 지역에 똑같이 있으면 Ambiguous로 후보를 돌려준다.
    주소가 아니면("건대입구역", "봉선동 이마트") 카카오 키워드 검색의 첫 결과를 쓴다."""
    q = text.strip()
    docs: list[dict] = []
    for page in range(1, ADDRESS_PAGES + 1):
        d = await _get(client, ADDRESS_URL, {"query": q, "size": 30, "page": page})
        docs += d.get("documents") or []
        if (d.get("meta") or {}).get("is_end", True):
            break
    # 마지막 이름이 똑같은 곳만 후보로 본다("충장로103번길", 오산 "부산중앙로"는 뺀다).
    # 앞에 붙인 지역 이름("광주 충장로"의 광주)은 주소 안에 있어야 한다.
    *region, name = q.split()
    exact = list({
        d["address_name"]: d for d in docs
        if d["address_name"].split()[-1] == name and all(r in d["address_name"] for r in region)
    }.values())
    if len(exact) == 1:
        return Place(exact[0]["address_name"], float(exact[0]["y"]), float(exact[0]["x"]))
    if len(exact) > 1:
        return Ambiguous(tuple(d["address_name"] for d in exact[:MAX_OPTIONS]))

    docs = (await _get(client, URL, {"size": 1, "query": q})).get("documents") or []
    if not docs:
        return None
    d = docs[0]
    return Place(d["place_name"], float(d["y"]), float(d["x"]))
