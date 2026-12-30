import logging
import time
import traceback

import httpx
import pytest
import respx

from pday.clients.kopis import URL, KopisError, fetch, parse

KEY = "secret-test-key"


def xml(*rows):
    return "<dbs>" + "".join(f"<db>{r}</db>" for r in rows) + "</dbs>"


def detail(i, venue="FC1"):
    return (f"<mt20id>{i}</mt20id><prfnm>가짜 연극 &amp; 노래</prfnm><genrenm>연극</genrenm><mt10id>{venue}</mt10id>"
            "<prfpdfrom>2026.12.01</prfpdfrom><prfpdto>2027.01.31</prfpdto><dtguidance>수요일(20:00)</dtguidance>"
            "<relates><relate><relatenm>가예매</relatenm><relateurl>http://a.test/1</relateurl></relate>"
            "<relate><relatenm>나쁜</relatenm><relateurl>javascript:alert(1)</relateurl></relate>"
            "<relate><relatenm>빈</relatenm><relateurl> </relateurl></relate></relates>")


VENUE = "<mt10id>FC1</mt10id><fcltynm>가짜 극장</fcltynm><la>37.58</la><lo>127.00</lo>"


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("KOPIS_API_KEY", KEY)


async def run(known=None, allow=lambda: True, gap=0.0):
    async with httpx.AsyncClient() as c:
        return await fetch(c, "2026-12-30", "2027-01-05", known or {}, allow, gap)


@respx.mock
async def test_list_detail_venue_become_performances():
    listing = respx.get(f"{URL}/pblprfr").respond(text=xml("<mt20id>PF1</mt20id>", "<mt20id>PF2</mt20id>"))
    respx.get(f"{URL}/pblprfr/PF1").respond(text=xml(detail("PF1")))
    respx.get(f"{URL}/pblprfr/PF2").respond(text=xml(detail("PF2")))
    venue = respx.get(f"{URL}/prfplc/FC1").respond(text=xml(VENUE))
    a, b = await run()
    assert (a.id, a.name, a.venue.name, a.venue.lat) == ("PF1", "가짜 연극 & 노래", "가짜 극장", 37.58)
    assert (a.first_day, a.last_day) == ("2026-12-01", "2027-01-31")
    assert a.links == (("가예매", "http://a.test/1"),)  # http(s)가 아니거나 빈 링크는 버린다
    assert venue.call_count == 1
    assert "python" not in listing.calls[0].request.headers["user-agent"]
    # 아는 공연장은 다시 묻지 않는다
    assert len(await run({"FC1": a.venue})) == 2 and venue.call_count == 1


@respx.mock
async def test_children_shows_are_left_out_by_flag_not_by_age():
    respx.get(f"{URL}/pblprfr").respond(text=xml("<mt20id>PF1</mt20id>", "<mt20id>PF2</mt20id>"))
    respx.get(f"{URL}/pblprfr/PF1").respond(text=xml(detail("PF1", "FC9") + "<child>Y</child>"))
    respx.get(f"{URL}/pblprfr/PF2").respond(text=xml(detail("PF2") + "<child>N</child><prfage>12개월 이상</prfage>"))
    respx.get(f"{URL}/prfplc/FC1").respond(text=xml(VENUE))  # FC9를 물으면 respx가 실패시킨다
    assert [p.id for p in await run()] == ["PF2"]


def test_bad_bodies():
    with pytest.raises(KopisError, match="02"):  # 키가 틀려도 HTTP 200으로 온다
        parse(xml("<returncode>02</returncode>").encode())
    assert parse(xml("<returncode>04</returncode>").encode()) == []
    for body in (b"<!DOCTYPE x><dbs/>", b"not xml", b" " * 5_000_001):
        with pytest.raises(KopisError):
            parse(body)


@respx.mock
async def test_key_never_reaches_errors_or_logs(caplog):
    caplog.set_level(logging.DEBUG)
    for mock in ({"return_value": httpx.Response(500)}, {"side_effect": httpx.ConnectError(f"service={KEY}")}):
        respx.get(f"{URL}/pblprfr").mock(**mock)
        with pytest.raises(KopisError) as e:
            await run()
        assert KEY not in "".join(traceback.format_exception(e.value))  # log.exception이 남기는 글 전체
    assert KEY not in caplog.text


@respx.mock
async def test_too_many_failed_details_or_cap_stop_the_batch():
    respx.get(f"{URL}/pblprfr").respond(text=xml("<mt20id>PF1</mt20id>", "<mt20id>PF2</mt20id>"))
    respx.get(f"{URL}/pblprfr/PF1").respond(text=xml(detail("PF1")))
    respx.get(f"{URL}/pblprfr/PF2").respond(500)
    with pytest.raises(KopisError, match="2건 중 1건 실패"):
        await run()
    with pytest.raises(KopisError, match="상한"):
        await run(allow=lambda: False)


@respx.mock
async def test_requests_are_spaced():
    # KOPIS는 1초에 20회 조회하면 서비스를 멈춘다.
    respx.get(f"{URL}/pblprfr").respond(text=xml(*(f"<mt20id>PF{i}</mt20id>" for i in range(5))))
    for i in range(5):
        respx.get(f"{URL}/pblprfr/PF{i}").respond(text=xml(detail(f"PF{i}")))
    respx.get(f"{URL}/prfplc/FC1").respond(text=xml(VENUE))
    start = time.monotonic()
    await run(gap=0.05)
    assert time.monotonic() - start >= 0.05 * 6  # 요청 7번 사이의 간격 6번
