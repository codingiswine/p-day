"""화면 표기."""
from .geo import round_half_up


def say(hhmm_text: str) -> str:
    """"19:10" → "저녁 7시 10분", 자정 넘긴 "24:30" → "야간 12시 30분"."""
    h, m = (int(x) for x in hhmm_text.split(":"))
    h %= 24
    part = "야간" if h >= 22 or h < 5 else "저녁" if h >= 18 else "오후" if h >= 12 else "오전"
    return f"{part} {h % 12 or 12}시" + (f" {m}분" if m else "")


def km(x: float) -> str:
    return f"{round_half_up(x * 1000)}m" if x < 1 else f"{x:.1f}km"


def wait(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes}분 뒤"
    rest = f" {minutes % 60}분" if minutes % 60 else ""
    return f"{minutes // 60}시간{rest} 뒤"


def say_date(ymd: str) -> str:
    return f"{int(ymd[5:7])}월 {int(ymd[8:10])}일"
