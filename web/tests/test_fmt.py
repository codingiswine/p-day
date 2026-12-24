from pday.fmt import km, say, say_date, wait


def test_say():
    assert say("19:10") == "저녁 7시 10분"
    assert say("24:30") == "야간 12시 30분"
    assert say("12:00") == "오후 12시"
    assert say("09:05") == "오전 9시 5분"


def test_km():
    assert km(0.35) == "350m"
    assert km(2.04) == "2.0km"


def test_wait():
    assert wait(30) == "30분 뒤"
    assert wait(90) == "1시간 30분 뒤"
    assert wait(120) == "2시간 뒤"


def test_say_date():
    assert say_date("2026-12-26") == "12월 26일"
