import json
import re
from datetime import datetime
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from pday.clients.tmap import CarRoute, WalkRoute
from pday.main import create_app
from pday.models import Cinema, LotteHome, Movie, Place, PlaySeq
from tests.fakes import fake_deps

HOME = LotteHome((Cinema("1|1|1", "충장로", 35.148, 126.915),), (Movie("77", "듄: 파트 3"),), ("2026-12-22",))
NOW = datetime(2026, 12, 22, 10, 0)
PLACES = {"충장로": Place("충장로", 35.149, 126.914)}
Q = {"movie": "듄3", "day": "오늘", "time": "저녁 7시", "place": "충장로"}


def seqs(_cinema_id, _date, code):
    if code:
        return [PlaySeq("19:20", "22:01", "9관", 41, 43)]
    return [PlaySeq("19:20", "22:01", "9관", 41, 43, Movie("77", "듄: 파트 3"))]


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LEGACY_URL", raising=False)


def client(deps=None, llm=None):
    d = deps or fake_deps(HOME, seqs=seqs, places=PLACES, now=NOW, car=CarRoute(3, 0.5, 4800), walk=WalkRoute(4, 0.3))
    return TestClient(create_app(make_deps=lambda: d, llm=llm))


def invalid(name, html):
    return re.search(rf'name="{name}"[^>]*aria-invalid="true"', html)


def test_home_page():
    r = client().get("/")
    assert r.status_code == 200
    assert "근처에서 볼래요." in r.text
    assert 'value="듄: 파트 3"' in r.text
    assert 'href="http://localhost:3000/movies"' in r.text
    assert 'action="/today/ask"' in r.text
    assert r.text.index("지금 볼 수 있는 영화!!") < r.text.index("색칠된 칸을 눌러")
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_movie_result():
    r = client().get("/today/movie", params=Q)
    assert r.status_code == 200
    assert "롯데시네마 충장로 9관" in r.text
    assert "저녁 7시 20분" in r.text
    assert "남은 좌석 41석" in r.text
    assert 'href="https://www.lottecinema.co.kr/NLCHS/Ticketing?movieCd=77' in r.text
    assert 'target="_blank" rel="noopener"' in r.text


def test_movie_is_optional_and_empty_place_is_marked():
    assert "듄: 파트 3" in client().get("/today/movie", params={**Q, "movie": ""}).text
    r = client().get("/today/movie", params={**Q, "place": ""})
    assert "위치를 적거나 현재 위치로 채워 주세요." in r.text
    assert invalid("place", r.text)


def test_input_is_escaped():
    r = client().get("/", params={"movie": '"><script>x</script>'})
    assert "<script>x</script>" not in r.text


def test_upstream_error_shows_retry():
    d = fake_deps(HOME, now=NOW)

    async def down():
        raise RuntimeError("down")

    d.home = down
    r = client(d).get("/today/movie", params=Q)
    assert r.status_code == 502 and "다시 시도" in r.text


def test_search_limit_20_per_minute():
    c = client()
    for _ in range(20):
        assert c.get("/today/movie", params=Q).status_code == 200
    assert c.get("/today/movie", params=Q).status_code == 429


def now_client():
    pick = PlaySeq("13:30", "15:30", "3관", 12, 40, Movie("88", "가짜 영화"))
    d = fake_deps(HOME, seqs=lambda c, d_, code: [] if code else [pick], places=PLACES, now=datetime(2026, 12, 22, 13, 0))
    return client(d)


def test_now_shows_one_pick():
    r = now_client().get("/today/now", params={"place": "충장로"})
    assert r.status_code == 200
    assert "가짜 영화" in r.text
    assert "오후 1시 30분에 보세요" in r.text
    assert "30분 뒤 시작" in r.text
    assert "movieCd=88" in r.text


def test_now_needs_place():
    r = now_client().get("/today/now", params={"place": ""})
    assert invalid("place", r.text)
