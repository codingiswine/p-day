"""화면 표기. 회차 시각은 극장 표기 그대로 24시간제("19:20", 자정을 넘기면 "25:10")로 쓴다."""
from .geo import round_half_up


def km(x: float) -> str:
    return f"{round_half_up(x * 1000)}m" if x < 1 else f"{x:.1f}km"


def wait(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes}분 뒤"
    rest = f" {minutes % 60}분" if minutes % 60 else ""
    return f"{minutes // 60}시간{rest} 뒤"


def say_date(ymd: str) -> str:
    return f"{int(ymd[5:7])}월 {int(ymd[8:10])}일"
