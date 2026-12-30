from datetime import date, timedelta

from pday.schedule import HOLIDAYS, times_on

S = "화요일 ~ 금요일(20:00), 토요일(15:00,19:00), HOL(14:00)"


def on(text, day):
    r = times_on(text, day)
    return r and r.times


def test_weekday_range_and_days_off():
    assert on(S, "2027-01-05") == ("20:00",)  # 화
    assert on(S, "2027-01-09") == ("15:00", "19:00")  # 토
    assert on(S, "2027-01-04") == ()  # 월: 공연 없음
    assert on("토요일 ~ 월요일(9:30)", "2027-01-04") == ("09:30",)  # 주를 넘는 범위


def test_holiday_uses_hol_or_weekday_and_is_marked():
    r = times_on(S, "2027-01-01")  # 금, 신정
    assert r.times == ("14:00",) and r.holiday
    r = times_on("금요일(20:00)", "2027-01-01")
    assert r.times == ("20:00",) and r.holiday
    assert not times_on(S, "2027-01-05").holiday


def test_unknown_text_is_not_guessed():
    for bad in ("", "추후 공지", S + " 단, 1/3 공연 없음", "화요일(저녁)", "화요일(25:00)", "화요일()"):
        assert times_on(bad, "2027-01-05") is None, bad


def test_holidays_cover_the_search_window():
    # 실패하면 schedule.HOLIDAYS에 다음 해 월력요항을 더한다.
    assert (date.today() + timedelta(days=7)).year in HOLIDAYS
