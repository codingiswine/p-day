import os

import httpx

from ..models import Place

URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


async def geocode(client: httpx.AsyncClient, text: str) -> Place | None:
    """위치 글자("광주 충장로", "봉선동 이마트") → 좌표. 카카오 키워드 검색의 첫 결과를 쓴다."""
    key = os.environ.get("KAKAO_REST_API_KEY")
    if not key:
        raise RuntimeError("KAKAO_REST_API_KEY가 없습니다.")
    r = await client.get(URL, params={"size": 1, "query": text}, headers={"Authorization": f"KakaoAK {key}"}, timeout=8)
    r.raise_for_status()
    docs = r.json().get("documents") or []
    if not docs:
        return None
    d = docs[0]
    return Place(d["place_name"], float(d["y"]), float(d["x"]))
