from pday.fmt import clock, km, say_date, wait


def test_km():
    assert km(0.35) == "350m"
    assert km(2.04) == "2.0km"


def test_wait():
    assert wait(30) == "30분 뒤"
    assert wait(90) == "1시간 30분 뒤"
    assert wait(120) == "2시간 뒤"


def test_say_date():
    assert say_date("2026-12-26") == "12월 26일"


def test_clock():
    assert clock("저녁 7시~9시") == "19:00~21:00"
    assert clock("1420") == "14:20"
    assert clock("아무때나") == "아무때나"
