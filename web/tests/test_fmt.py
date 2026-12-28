from pday.fmt import clock, grade, km, room, say_date, wait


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


def test_grade():
    assert grade("전체") == "전체 관람가"
    assert grade("12") == "12세 이상"
    assert grade("청불") == "청불"
    assert grade("") == ""


def test_room():
    assert room("4관", "샤롯데") == "4관 샤롯데"
    assert room("9관", "일반") == "9관"
    assert room("9관", "") == "9관"
    assert room("2관 샤롯데", "샤롯데") == "2관 샤롯데"  # 관 이름에 이미 있으면 붙이지 않는다
    assert room("샤롯데", "샤롯데") == "샤롯데"
