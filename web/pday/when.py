"""칸에 쓴 날짜·시간 해석. LLM 없이 자주 쓰는 표현만 받는다."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta


@dataclass(frozen=True)
class TimeRange:
    start: int  # 자정부터 분
    end: int | None = None


def to_min(hhmm_text: str) -> int:
    h, m = hhmm_text.split(":")
    return int(h) * 60 + int(m)


def hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_day(text: str, now: datetime) -> str | None:
    t = re.sub(r"\s", "", text)
    today = now.date()
    rel = {"오늘": 0, "내일": 1, "모레": 2}.get(t)
    if rel is not None:
        return (today + timedelta(days=rel)).isoformat()
    try:
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        if m := re.fullmatch(r"(\d{1,2})(?:월|/)(\d{1,2})일?", t):
            month, day = int(m[1]), int(m[2])
            # 이미 지난 달이면 다음 해로 본다 (12월에 "1월 3일").
            year = today.year + 1 if month < today.month else today.year
            return date(year, month, day).isoformat()
    except ValueError:
        return None
    return None


_PM = re.compile(r"오후|저녁|밤")


def _clock(text: str, pm_default: bool) -> int | None:
    t = text.strip()
    if m := re.fullmatch(r"(\d{1,2}):(\d{2})", t):
        h, minute = int(m[1]), int(m[2])
    elif re.fullmatch(r"\d{1,4}", t):
        # 숫자만 쓰면 24시간제로 읽는다: "14" → 14:00, "1420" → 14:20, "930" → 09:30.
        h, minute = (int(t), 0) if len(t) <= 2 else (int(t[:-2]), int(t[-2:]))
        if pm_default and h < 12:
            h += 12
    else:
        m = re.fullmatch(r"(?:오전|오후|저녁|밤|아침|낮)?\s*(\d{1,2})시(?:\s*(\d{1,2})분|\s*반)?", t)
        if not m:
            return None
        h = int(m[1])
        minute = int(m[2]) if m[2] else (30 if t.endswith("반") else 0)
        if (_PM.search(t) or pm_default) and h < 12:
            h += 12
    if h > 23 or minute > 59:
        return None
    return h * 60 + minute


def parse_time(text: str) -> TimeRange | None:
    parts = [re.sub(r"까지$", "", s).strip() for s in re.split(r"~|-|부터", text)]
    start = _clock(parts[0], False)
    if start is None:
        return None
    if len(parts) == 1 or parts[1] == "":
        return TimeRange(start)
    # "저녁 7시~9시"의 9시는 앞의 오후를 따른다.
    end = _clock(parts[1], start >= 12 * 60 and "오전" not in parts[1])
    return None if end is None or end <= start else TimeRange(start, end)
