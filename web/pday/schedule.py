"""KOPIS 공연 시간 글("화요일 ~ 금요일(20:00), 토요일(15:00,19:00), HOL(14:00)") → 그날의 시작 시각."""
import re
from dataclasses import dataclass
from datetime import date

WEEK = "월화수목금토일"
PART = re.compile(r"([월화수목금토일])요일(?:\s*~\s*([월화수목금토일])요일)?\s*\(([^)]*)\)|HOL\s*\(([^)]*)\)")
CLOCK = re.compile(r"(?:[01]?\d|2[0-3]):[0-5]\d")

# 평일에 걸리는 날까지 포함한 관공서 공휴일. 출처: 우주항공청 2027년 월력요항(2026-06-29 발표), 한국천문연구원 달력자료.
# 해마다 한 번 다음 해를 더한다. 없는 해가 되면 tests/test_schedule.py가 실패한다. 임시공휴일은 정해지면 더한다.
HOLIDAYS = {
    2026: {"12-25"},  # 만든 날(12-30) 이후로 쓰므로 남은 것만
    2027: {
        "01-01", "02-06", "02-07", "02-08", "02-09", "03-01", "05-01", "05-03", "05-05", "05-13", "06-06",
        "07-17", "07-19", "08-15", "08-16", "09-14", "09-15", "09-16", "10-03", "10-04", "10-09", "10-11",
        "12-25", "12-27",
    },
}


@dataclass(frozen=True)
class DayTimes:
    times: tuple[str, ...]
    holiday: bool  # 공휴일은 시간이 달라질 수 있어 화면에서 확인을 권한다


def is_holiday(day: str) -> bool:
    return day[5:] in HOLIDAYS.get(int(day[:4]), ())


def times_on(schedule: str, day: str) -> DayTimes | None:
    """그날 시작 시각. 공연이 없는 요일이면 빈 목록, 형식 밖의 글이 섞였으면 None(추측하지 않는다).
    HOL은 공휴일 시간으로 본다. KOPIS 설명 화면에는 뜻이 없어 이름으로 짐작한 것이다."""
    if not schedule.strip() or PART.sub("", schedule).strip(" ,\r\n\t"):
        return None
    weekday = date.fromisoformat(day).weekday()
    normal: set[str] = set()
    hol: set[str] = set()
    for a, b, times, hol_times in PART.findall(schedule):
        clocks = [t.strip() for t in (times or hol_times).split(",")]
        if not all(CLOCK.fullmatch(t) for t in clocks):
            return None
        clocks = [t.zfill(5) for t in clocks]
        if not a:
            hol.update(clocks)
        else:
            first = WEEK.index(a)
            span = (WEEK.index(b or a) - first) % 7
            if (weekday - first) % 7 <= span:
                normal.update(clocks)
    holiday = is_holiday(day)
    return DayTimes(tuple(sorted(hol if holiday and hol else normal)), holiday)
