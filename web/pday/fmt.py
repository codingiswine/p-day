"""화면 표기. 회차 시각은 극장 표기 그대로 24시간제("19:20", 자정을 넘기면 "25:10")로 쓴다."""
from .geo import round_half_up
from .when import hhmm, parse_time


def clock(text: str) -> str:
    """입력한 시간을 24시간제로 다시 쓴다: "저녁 7시~9시" → "19:00~21:00", "1420" → "14:20". 못 읽으면 그대로."""
    r = parse_time(text)
    if r is None:
        return text
    return hhmm(r.start) + (f"~{hhmm(r.end)}" if r.end is not None else "")


def km(x: float) -> str:
    return f"{round_half_up(x * 1000)}m" if x < 1 else f"{x:.1f}km"


def wait(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes}분 뒤"
    rest = f" {minutes % 60}분" if minutes % 60 else ""
    return f"{minutes // 60}시간{rest} 뒤"


def say_date(ymd: str) -> str:
    return f"{int(ymd[5:7])}월 {int(ymd[8:10])}일"


def grade(g: str) -> str:
    """롯데 관람등급 표기: "전체" → "전체 관람가", "12" → "12세 이상"."""
    if g == "전체":
        return "전체 관람가"
    return f"{g}세 이상" if g.isdigit() else g


def room(screen: str, hall: str) -> str:
    """"4관" + "샤롯데" → "4관 샤롯데". 일반관이거나 관 이름에 이미 있으면("2관 샤롯데") 관 이름만."""
    return f"{screen} {hall}" if hall and hall != "일반" and hall not in screen else screen
