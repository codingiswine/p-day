import httpx
import pytest
import respx

from pday.clients import kakao, tmap
from pday.clients.tmap import CarRoute, TransitLeg, TransitRoute, WalkRoute
from pday.models import Ambiguous, Place, Point

A = Point(35.1, 126.9)
B = Point(35.2, 126.95)


@pytest.fixture(autouse=True)
def _keys(monkeypatch):
    monkeypatch.setenv("TMAP_APP_KEY", "test-tmap")
    monkeypatch.setenv("KAKAO_REST_API_KEY", "test-kakao")
    monkeypatch.delenv("TMAP_TRANSIT_APP_KEY", raising=False)


@respx.mock
async def test_car_route():
    route = respx.post(tmap.CAR_URL).mock(return_value=httpx.Response(200, json={
        "features": [{"properties": {"totalTime": 780, "totalDistance": 4400, "taxiFare": 7500}}]}))
    async with httpx.AsyncClient() as c:
        assert await tmap.car_route(c, A, B) == CarRoute(13, 4.4, 7500)
    assert route.calls[0].request.headers["appKey"] == "test-tmap"


@respx.mock
async def test_walk_route():
    respx.post(tmap.WALK_URL).mock(return_value=httpx.Response(200, json={
        "features": [{"properties": {"totalTime": 2880, "totalDistance": 3600}}]}))
    async with httpx.AsyncClient() as c:
        assert await tmap.walk_route(c, A, B) == WalkRoute(48, 3.6)


@respx.mock
async def test_403_or_missing_key_is_none(monkeypatch):
    route = respx.post(tmap.CAR_URL).mock(return_value=httpx.Response(403, json={"error": {}}))
    async with httpx.AsyncClient() as c:
        assert await tmap.car_route(c, A, B) is None
        monkeypatch.delenv("TMAP_APP_KEY")
        assert await tmap.car_route(c, A, B) is None
    assert route.call_count == 1


@respx.mock
async def test_transit_zero_fare_is_none_and_own_key(monkeypatch):
    monkeypatch.setenv("TMAP_TRANSIT_APP_KEY", "test-transit")
    route = respx.post(tmap.TRANSIT_URL).mock(return_value=httpx.Response(200, json={"metaData": {"plan": {"itineraries": [{
        "totalTime": 1560, "transferCount": 0, "totalWalkTime": 360, "fare": {"regular": {"totalFare": 0}},
        "legs": [
            {"mode": "WALK", "sectionTime": 120, "start": {"name": "출발지"}, "end": {"name": "금남로4가역"}},
            {"mode": "BUS", "route": "간선:송정98", "sectionTime": 1140, "start": {"name": "금남로4가역"}, "end": {"name": "송정역"}},
            {"mode": "WALK", "sectionTime": 20, "start": {"name": "송정역"}, "end": {"name": "도착지"}},
        ],
    }]}}}))
    async with httpx.AsyncClient() as c:
        r = await tmap.transit_routes(c, A, B)
    assert route.calls[0].request.headers["appKey"] == "test-transit"
    assert r == (TransitRoute(26, 0, None, 6, (
        TransitLeg("WALK", None, 120, "출발지", "금남로4가역"),
        TransitLeg("BUS", "간선:송정98", 1140, "금남로4가역", "송정역"),
        TransitLeg("WALK", None, 20, "송정역", "도착지"),
    )),)
    assert tmap.describe(r[0].legs, "롯데시네마 광주광산") == [
        "도보 2분 → 금남로4가역 정류장",
        "금남로4가역 정류장에서 송정98번 버스 승차 → 송정역 정류장 하차 (19분)",
        "도보 1분 미만 → 롯데시네마 광주광산",
    ]


def test_describe_transfer_and_subway():
    legs = (
        TransitLeg("WALK", None, 180, "출발지", "강남"),
        TransitLeg("SUBWAY", "수도권2호선", 1200, "강남", "건대입구"),
        TransitLeg("WALK", None, 0, "건대입구", "건대입구"),  # 0초 환승 도보는 뺀다
        TransitLeg("BUS", "지선:2224", 300, "건대입구역", "어린이대공원"),
        TransitLeg("WALK", None, 240, "어린이대공원", "도착지"),
    )
    assert tmap.describe(legs, "롯데시네마 건대입구") == [
        "도보 3분 → 강남역",
        "강남역에서 지하철 수도권2호선 승차 → 건대입구역 하차 (20분)",
        "건대입구역 정류장에서 2224번 버스 승차 → 어린이대공원 정류장 하차 (5분)",
        "도보 4분 → 롯데시네마 건대입구",
    ]


def test_kakao_map_url():
    assert tmap.kakao_map_url("롯데시네마 충장로", Point(35.148, 126.915)) == (
        "https://map.kakao.com/link/to/%EB%A1%AF%EB%8D%B0%EC%8B%9C%EB%84%A4%EB%A7%88%20%EC%B6%A9%EC%9E%A5%EB%A1%9C,35.148,126.915"
    )


NO_ADDRESS = {"documents": [], "meta": {"is_end": True}}


def addr(*names):
    return [{"address_name": n, "y": "35.1", "x": "126.9"} for n in names]


@respx.mock
async def test_geocode_falls_back_to_keyword():
    respx.get(url__startswith=kakao.ADDRESS_URL).mock(return_value=httpx.Response(200, json=NO_ADDRESS))
    route = respx.get(url__startswith=kakao.URL).mock(return_value=httpx.Response(200, json={
        "documents": [{"place_name": "이마트 봉선점", "y": "35.13", "x": "126.91"}]}))
    async with httpx.AsyncClient() as c:
        assert await kakao.geocode(c, "봉선동 이마트") == Place("이마트 봉선점", 35.13, 126.91)
    assert route.calls[0].request.headers["Authorization"] == "KakaoAK test-kakao"


@respx.mock
async def test_geocode_no_result():
    respx.get(url__startswith=kakao.ADDRESS_URL).mock(return_value=httpx.Response(200, json=NO_ADDRESS))
    respx.get(url__startswith=kakao.URL).mock(return_value=httpx.Response(200, json={"documents": []}))
    async with httpx.AsyncClient() as c:
        assert await kakao.geocode(c, "없는곳") is None


@respx.mock
async def test_same_road_name_in_several_regions_asks_which():
    # 실제 "충장로"처럼 1쪽에 없고 다음 쪽에 나오는 지역도 후보에 넣는다. 이름이 다른 "충장로103번길"은 뺀다.
    pages = [
        {"documents": addr("경기 고양시 덕양구 충장로", "경기 안산시 상록구 충장로", "경기 고양시 덕양구 충장로103번길"), "meta": {"is_end": False}},
        {"documents": addr("전남광주통합특별시 동구 충장로"), "meta": {"is_end": True}},
    ]
    route = respx.get(url__startswith=kakao.ADDRESS_URL).mock(side_effect=[httpx.Response(200, json=p) for p in pages])
    keyword = respx.get(url__startswith=kakao.URL)
    async with httpx.AsyncClient() as c:
        assert await kakao.geocode(c, "충장로") == Ambiguous(
            ("경기 고양시 덕양구 충장로", "경기 안산시 상록구 충장로", "전남광주통합특별시 동구 충장로"))
    assert route.call_count == 2 and not keyword.called


@respx.mock
async def test_region_prefixed_address_is_used_directly():
    respx.get(url__startswith=kakao.ADDRESS_URL).mock(return_value=httpx.Response(200, json={
        "documents": [{"address_name": "전남광주통합특별시 동구 충장로", "y": "35.148", "x": "126.915"}], "meta": {"is_end": True}}))
    async with httpx.AsyncClient() as c:
        assert await kakao.geocode(c, "광주 충장로") == Place("전남광주통합특별시 동구 충장로", 35.148, 126.915)


@respx.mock
async def test_one_address_with_a_different_name_is_not_used():
    # "부산 중앙로"를 찾았는데 주소 검색은 경기 오산시 "부산중앙로" 하나만 준다. 키워드 검색으로 넘긴다.
    respx.get(url__startswith=kakao.ADDRESS_URL).mock(return_value=httpx.Response(200, json={
        "documents": addr("경기 오산시 부산중앙로"), "meta": {"is_end": True}}))
    respx.get(url__startswith=kakao.URL).mock(return_value=httpx.Response(200, json={
        "documents": [{"place_name": "중앙역 부산1호선", "y": "35.10", "x": "129.03"}]}))
    async with httpx.AsyncClient() as c:
        assert await kakao.geocode(c, "부산 중앙로") == Place("중앙역 부산1호선", 35.10, 129.03)


XSS = "<img src=x onerror=alert(1)>"


@respx.mock
async def test_numbers_from_tmap_are_numbers_or_dropped():
    # 화면은 이 값을 innerHTML에 넣는다. 숫자가 아니면 경로를 버려 카카오맵 링크로 대신한다.
    respx.post(tmap.CAR_URL).mock(return_value=httpx.Response(200, json={
        "features": [{"properties": {"totalTime": "780", "totalDistance": 4400, "taxiFare": XSS}}]}))
    respx.post(tmap.TRANSIT_URL).mock(return_value=httpx.Response(200, json={"metaData": {"plan": {"itineraries": [{
        "totalTime": 900, "transferCount": XSS, "fare": {"regular": {"totalFare": 1500}}, "totalWalkTime": 60, "legs": []}]}}}))
    async with httpx.AsyncClient() as c:
        assert await tmap.car_route(c, A, B) is None
        assert await tmap.transit_routes(c, A, B) is None
