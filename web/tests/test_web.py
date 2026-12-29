import json
import re
from datetime import datetime
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from pday.clients.tmap import CarRoute, WalkRoute
from pday.main import create_app
from pday.models import Ambiguous, Cinema, LotteHome, Movie, Place, PlaySeq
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
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp


def test_movie_result():
    r = client().get("/today/movie", params=Q)
    assert r.status_code == 200
    assert "롯데시네마 충장로 9관" in r.text
    assert "12월 22일 19:20" in r.text
    assert "남은 좌석 41석" in r.text
    assert "오늘 19:00" in r.text  # 입력한 "저녁 7시"를 24시간제로 다시 보여 준다
    assert 'href="https://www.lottecinema.co.kr/NLCHS/Cinema/Detail?divisionCode=1&amp;detailDivisionCode=1&amp;cinemaID=1' in r.text
    assert "충장로 시간표에서 12월 22일 → 19:20(9관)" in r.text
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
    later = PlaySeq("14:10", "16:10", "5관", 30, 40, Movie("89", "다른 영화"))
    d = fake_deps(HOME, seqs=lambda c, d_, code: [] if code else [pick, later], places=PLACES, now=datetime(2026, 12, 22, 13, 0))
    return client(d)


def test_now_shows_one_pick():
    r = now_client().get("/today/now", params={"place": "충장로"})
    assert r.status_code == 200
    assert "가짜 영화" in r.text
    assert "13:30에 보세요" in r.text
    assert "<strong>30분 뒤</strong> 시작" in r.text
    assert "cinemaID=1" in r.text
    assert "시작이에요.<br>" in r.text
    # 맨 앞 1편 아래에 시간이 빠듯할 때 고를 회차
    assert r.text.index("13:30에 보세요") < r.text.index("시간이 빠듯하면 이 회차도 있어요") < r.text.index("다른 영화")
    assert "<strong>1시간 10분 뒤</strong>" in r.text
    assert "<strong>30분 뒤</strong>" in r.text


def test_now_needs_place_next_to_the_button():
    r = now_client().get("/today/now", params={"place": ""})
    assert invalid("place", r.text)
    assert '<span class="now-place">' in r.text  # 버튼 옆 위치 칸이 열려 있다
    assert "위치를 적거나 현재 위치로 채워 주세요." in r.text


def test_home_hides_now_place_until_needed():
    assert '<span class="now-place" hidden>' in client().get("/").text


GOOD = {"dates": ["2026-12-22"], "time_from": "19:00", "time_to": None, "places": ["충장로"], "movie": "듄"}


def understood_llm(payload):
    async def llm(_messages):
        return json.dumps(payload, ensure_ascii=False), 50
    return llm


def test_ask_result():
    r = client(llm=understood_llm(GOOD)).get("/today/ask", params={"text": "오늘 저녁 7시 충장로에서 듄"})
    assert r.status_code == 200 and "12월 22일 19:20" in r.text


def test_ask_clarify_fills_slots_and_marks_missing():
    r = client(llm=understood_llm({**GOOD, "places": []})).get("/today/ask", params={"text": "오늘 저녁 7시 듄"})
    assert 'value="2026-12-22"' in r.text and 'value="19:00"' in r.text
    assert invalid("place", r.text)


def test_ask_without_llm_or_bad_output():
    assert "칸으로 입력해 주세요" in client().get("/today/ask", params={"text": "아무거나"}).text
    r = client(llm=understood_llm({"dates": "x"})).get("/today/ask", params={"text": "아무거나"})
    assert "문장을 이해하지 못했어요" in r.text


def test_ask_blank_text():
    r = client(llm=understood_llm(GOOD)).get("/today/ask", params={"text": "  "})
    assert "하고 싶은 걸 적어 주세요." in r.text


def test_ask_daily_cap(monkeypatch):
    monkeypatch.setenv("TODAY_LLM_DAILY_CAP", "1")
    c = client(llm=understood_llm(GOOD))
    assert "12월 22일 19:20" in c.get("/today/ask", params={"text": "a"}).text
    assert "칸으로 입력해 주세요" in c.get("/today/ask", params={"text": "a"}).text


def test_route_rejects_non_cinema_far_origin_and_bad_coords():
    c = client()
    assert c.get("/today/route", params={"flat": "35.149", "flng": "126.914", "tlat": "37.5", "tlng": "127.0"}).status_code == 400
    assert c.get("/today/route", params={"flat": "37.5", "flng": "127.0", "tlat": "35.148", "tlng": "126.915"}).status_code == 400
    assert c.get("/today/route", params={"flat": "abc", "flng": "1", "tlat": "1", "tlng": "1"}).status_code == 400


def test_route_name_comes_from_cinema_list():
    r = client().get("/today/route", params={"name": "<script>", "flat": "35.1491", "flng": "126.9141", "tlat": "35.148", "tlng": "126.915"})
    assert r.status_code == 200
    body = r.json()
    assert body["near"] is True and body["transit"] is None
    assert body["walk"] == {"minutes": 4, "km": 0.3}
    assert body["car"] == {"minutes": 3, "km": 0.5, "taxiFare": 4800}
    assert quote("롯데시네마 충장로") in body["kakaoUrl"] and "script" not in body["kakaoUrl"]


def test_ambiguous_place_shows_region_buttons_for_slots_and_lazy_mode():
    places = {**PLACES, "충장로": Ambiguous(("경기 고양시 덕양구 충장로", "전남광주통합특별시 동구 충장로"))}
    c = client(fake_deps(HOME, seqs=seqs, places=places, now=NOW))
    r = c.get("/today/movie", params=Q)
    assert "어느 충장로인가요?" in r.text
    assert 'data-fill="place" data-value="전남광주통합특별시 동구 충장로"' in r.text
    r = c.get("/today/now", params={"place": "충장로"})
    assert 'data-fill="now" data-value="경기 고양시 덕양구 충장로"' in r.text


def test_reload_does_not_restore_last_inputs():
    # 브라우저가 새로고침 때 칸 값(위치·현재 위치 좌표)을 되살리지 않게 한다.
    assert client().get("/").text.count('autocomplete="off"') == 3


def test_date_slot_has_calendar_and_after_word_is_its_own_span():
    html = client().get("/").text
    assert '<input type="date" class="day-pick"' in html
    assert '<span class="after">이후에</span>' in html  # 스크립트가 이 글자만 바꾼다(날짜 칸을 덮어쓰지 않게)


def test_result_shows_hall_end_and_grade():
    def fancy(_cinema_id, _date, code):
        return [PlaySeq("19:20", "22:01", "4관", 41, 43, None if code else Movie("77", "듄: 파트 3"), hall="샤롯데", grade="12")]
    d = fake_deps(HOME, seqs=fancy, places=PLACES, now=NOW)
    r = client(d).get("/today/movie", params=Q)
    assert "롯데시네마 충장로 4관 샤롯데" in r.text
    assert "12월 22일 19:20~22:01" in r.text
    assert "12세 이상" in r.text


def test_home_example_skips_special_hall_title():
    home = LotteHome(HOME.cinemas, (Movie("9", "(인피니티비전)듄: 파트 3"), Movie("77", "듄: 파트 3")), HOME.dates)
    r = client(fake_deps(home, seqs=seqs, places=PLACES, now=NOW)).get("/")
    assert 'value="듄: 파트 3"' in r.text


def test_search_daily_cap_across_all_ips(monkeypatch):
    # IP별 제한은 IP를 바꿔 가며 부르는 봇넷을 못 막는다. 서버 전체 하루 상한이 카카오·롯데 호출을 막는다.
    monkeypatch.setenv("TODAY_SEARCH_DAILY_CAP", "2")
    c = client()
    assert c.get("/today/movie", params=Q).status_code == 200
    assert c.get("/today/now", params={"place": "충장로"}).status_code == 200
    r = c.get("/today/movie", params=Q)
    assert r.status_code == 429 and "내일" in r.text


def far_route_client(calls):
    async def car(a, b):
        calls.append("car")
        return CarRoute(20, 8.0, 12000)

    async def walk(a, b):
        calls.append("walk")
        return WalkRoute(90, 7.0)

    async def transit(a, b):
        calls.append("transit")
        return ()

    d = fake_deps(HOME, seqs=seqs, places=PLACES, now=NOW)
    d = d.__class__(d.home, d.seqs, d.geocode, car, walk, transit, d.now)
    return TestClient(create_app(make_deps=lambda: d))


def test_route_daily_caps_fall_back_to_kakao_link(monkeypatch):
    monkeypatch.setenv("TODAY_ROUTE_DAILY_CAP", "2")
    monkeypatch.setenv("TODAY_TRANSIT_DAILY_CAP", "1")  # TMAP 대중교통 무료 한도(하루 10건)를 넘기지 않는다
    calls = []
    c = far_route_client(calls)
    p = {"flat": "35.10", "flng": "126.90", "tlat": "35.148", "tlng": "126.915"}
    for i in range(3):
        body = c.get("/today/route", params={**p, "flat": f"35.1{i}"}).json()
        assert "kakaoUrl" in body
    assert calls == ["car", "walk", "transit", "car", "walk"]  # 2번째는 대중교통 상한, 3번째는 길 찾기 상한
    assert body["car"] is None and body["walk"] is None and body["transit"] is None
