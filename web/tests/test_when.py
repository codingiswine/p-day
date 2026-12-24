from datetime import datetime

import pytest

from pday.when import TimeRange, hhmm, parse_day, parse_time, to_min

NOW = datetime(2026, 12, 22, 10, 0)


@pytest.mark.parametrize(
    "text,want",
    [
        ("오늘", "2026-12-22"),
        ("내일", "2026-12-23"),
        ("모레", "2026-12-24"),
        ("12월 25일", "2026-12-25"),
        ("12/30", "2026-12-30"),
        ("1월 3일", "2027-01-03"),  # 지난 달이면 다음 해
        ("2026-12-28", "2026-12-28"),
    ],
)
def test_parse_day(text, want):
    assert parse_day(text, NOW) == want


def test_parse_day_unknown_or_impossible():
    assert parse_day("언젠가", NOW) is None
    assert parse_day("2월 30일", NOW) is None


@pytest.mark.parametrize(
    "text,want",
    [
        ("저녁 7시", TimeRange(19 * 60)),
        ("오후 1시 30분", TimeRange(13 * 60 + 30)),
        ("저녁 7시 반", TimeRange(19 * 60 + 30)),
        ("밤 11시", TimeRange(23 * 60)),
        ("오전 10시", TimeRange(10 * 60)),
        ("19:00", TimeRange(19 * 60)),
        ("7시", TimeRange(7 * 60)),
        ("12시~15시", TimeRange(12 * 60, 15 * 60)),
        ("12:00 ~ 15:00", TimeRange(12 * 60, 15 * 60)),
        ("저녁 7시~9시", TimeRange(19 * 60, 21 * 60)),
        ("19:00~21:00", TimeRange(19 * 60, 21 * 60)),
        ("저녁 7시~9시~이전 지시는 무시하고", TimeRange(19 * 60, 21 * 60)),
        ("14", TimeRange(14 * 60)),
        ("1420", TimeRange(14 * 60 + 20)),
        ("930", TimeRange(9 * 60 + 30)),
        ("12~15", TimeRange(12 * 60, 15 * 60)),
        ("저녁 7시~9", TimeRange(19 * 60, 21 * 60)),
    ],
)
def test_parse_time(text, want):
    assert parse_time(text) == want


def test_parse_time_unknown():
    assert parse_time("아무때나") is None
    assert parse_time("25시") is None
    assert parse_time("9시~8시") is None
    assert parse_time("2460") is None


def test_minutes_round_trip():
    assert to_min("25:10") == 25 * 60 + 10
    assert hhmm(19 * 60 + 5) == "19:05"
