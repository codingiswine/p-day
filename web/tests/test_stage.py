from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from pday.clients.tmap import CarRoute, WalkRoute
from pday.main import create_app
from pday.models import Ambiguous, Cinema, LotteHome, Performance, Place, Point, Venue
from pday.search import Fix, Query
from pday.stage import Store, pick, search_stage
from pday.when import TimeRange
from tests.fakes import fake_deps

HERE = Place("혜화", 37.582, 127.002)
NEAR = Venue("FC1", "가짜 극장", 37.583, 127.003)  # 걸어서 2분
FAR = Venue("FC2", "먼 극장", 37.30, 127.00)  # 30km 밖
NOW = datetime(2026, 12, 30, 18, 0)  # 수
EVERY = "월요일 ~ 일요일"


def show(id="PF1", schedule=f"{EVERY}(20:00)", venue=NEAR, first="2026-12-01", last="2027-01-31", **kw):
    return Performance(id, f"공연 {id}", "연극", venue, first, last, schedule, **kw)


def deps(*items, now=NOW, places=None, **kw):
    d = fake_deps(LotteHome((Cinema("1|1|1", "혜화", 37.583, 127.0035),), (), ()), places=places or {"혜화": HERE}, now=now, **kw)
    d.stages = lambda: items
    return d


def starts(items, day="2026-12-30", time=TimeRange(0), now=NOW):
    return [(p.show.id, p.start) for p in pick(items, Point(HERE.lat, HERE.lng), day, time, now)]


def test_pick_needs_travel_plus_20_minutes():
    s = show(schedule=f"{EVERY}(18:21,18:22,20:00)")  # 걸어서 2분 + 여유 20분
    assert starts([s]) == [("PF1", "18:22")]
    assert starts([s], day="2026-12-31") == [("PF1", "18:21")]  # 오늘이 아니면 도착 시간을 따지지 않는다


def test_pick_filters_and_order():
    items = [show("LATE", f"{EVERY}(21:00)"), show("A", f"{EVERY}(19:00,20:00)"), show("FAR", venue=FAR),
             show("OVER", last="2026-12-29"), show("ODD", "추후 공지"), show("OFF", "목요일(20:00)"),
             show("B"), show("C", f"{EVERY}(20:30)")]
    assert starts(items) == [("A", "19:00"), ("B", "20:00"), ("C", "20:30")]
    assert starts(items, time=TimeRange(20 * 60, 20 * 60)) == [("A", "20:00"), ("B", "20:00")]


async def test_search_relaxes_to_next_day_and_says_so():
    r = await search_stage(Query(place="혜화"), deps(show(schedule="목요일(15:00)")))
    assert [(p.date, p.start) for p in r.picks] == [("2026-12-31", "15:00")]
    assert "다음 날인 12월 31일" in r.note
    r = await search_stage(Query(place="혜화", time="19:00~19:30"), deps(show()))
    assert r.picks[0].start == "20:00" and "19:00~19:30" in r.note
    assert (await search_stage(Query(place="혜화"), deps())).picks == ()


async def test_search_asks_back_on_bad_slots():
    d = deps(show())
    for q, field in ((Query(day="언젠가", place="혜화"), "day"), (Query(day="1월 20일", place="혜화"), "day"),
                     (Query(time="아무때", place="혜화"), "time"), (Query(), "place")):
        r = await search_stage(q, d)
        assert isinstance(r, Fix) and r.field == field


async def test_store_refreshes_daily_and_drops_after_two_days():
    clock, calls = [date(2026, 12, 30)], []

    async def fetch(first, last, known):
        calls.append((first, last, set(known)))
        if len(calls) > 2:
            raise RuntimeError("down")
        return (show(),)

    s = Store(fetch, lambda: clock[0])
    assert s.get() is None
    await s.refresh()
    await s.refresh()  # 같은 날은 한 번만
    clock[0] += timedelta(days=1)
    await s.refresh()
    assert calls == [("2026-12-30", "2027-01-05", set()), ("2026-12-31", "2027-01-06", {"FC1"})]
    clock[0] += timedelta(days=1)
    with pytest.raises(RuntimeError):
        await s.refresh()
    assert s.get()  # 실패해도 하루 지난 것은 쓴다
    clock[0] += timedelta(days=1)
    assert s.get() is None


def web(d):
    return TestClient(create_app(make_deps=lambda: d))


def test_stage_page():
    s = show(price="전석 30,000원", runtime="1시간 30분", links=(("가예매", "https://a.test/?x=1&y=2"),))
    html = web(deps(s)).get("/today/stage", params={"place": "혜화"}).text
    for part in ("공연 PF1", "가짜 극장", "12월 30일 20:00", "전석 30,000원", "1시간 30분", "가예매에서 예매",
                 'href="https://a.test/?x=1&amp;y=2" target="_blank" rel="noopener noreferrer"',
                 "남은 자리는 예매처에서 확인", "(재)예술경영지원센터 공연예술통합전산망"):
        assert part in html, part
    assert "공휴일이라" not in html
    assert "공휴일이라" in web(deps(s)).get("/today/stage", params={"place": "혜화", "day": "1월 1일", "time": "19:00"}).text


def test_stage_not_ready_or_down_keeps_movies_alive():
    d = deps()
    d.stages = lambda: None
    c = web(d)
    r = c.get("/today/stage", params={"place": "혜화"})
    assert r.status_code == 503 and "준비하고 있어요" in r.text
    assert c.get("/today/now", params={"place": "혜화"}).status_code == 200


def test_ask_back_stays_on_stage():
    c = web(deps(show(), places={"혜화": Ambiguous(("서울 혜화", "부산 혜화"))}))
    assert 'data-fill="now" data-kind="stage" data-value="서울 혜화"' in c.get("/today/stage", params={"place": "혜화"}).text
    assert 'id="now" data-last="stage"' in c.get("/today/stage", params={"place": "혜화"}).text  # 엔터도 공연 찾기로
    html = c.get("/today/stage", params={"place": "혜화", "day": "오늘", "time": "19:00"}).text
    assert 'data-fill="place" data-kind="stage" data-value="서울 혜화"' in html


def test_route_to_venue_uses_venue_name_even_next_to_a_cinema_or_without_lotte():
    d = deps(show(), car=CarRoute(3, 0.5, 4800), walk=WalkRoute(4, 0.3))
    p = {"flat": "37.582", "flng": "127.002", "tlat": "37.583", "tlng": "127.003"}
    r = web(d).get("/today/route", params=p)
    assert r.status_code == 200 and "%EA%B0%80%EC%A7%9C" in r.json()["kakaoUrl"]  # "가짜"

    async def down():
        raise RuntimeError("down")
    d.home = down
    assert web(d).get("/today/route", params=p).status_code == 200
    assert web(d).get("/today/route", params={**p, "tlat": "37.5"}).status_code == 400
