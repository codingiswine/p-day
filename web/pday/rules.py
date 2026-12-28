"""결과 규칙. LLM 없이 정한다: 시작 시각부터 30분 창, 3개가 안 되면 60분, 그래도 안 되면 120분 창.
영화를 정하지 않았으면 영화마다 가장 빠른 회차 1개, 시작이 빠른 순(같으면 가까운 극장)으로 최대 3개."""
from dataclasses import dataclass

from .match import movie_key
from .models import Cinema, Movie
from .when import to_min

WINDOWS = (30, 60, 120)  # 120: 가까운 지점의 조금 늦은 회차가 빠지지 않게
COUNT = 3


@dataclass(frozen=True)
class Show:
    date: str
    cinema: Cinema
    km: float
    movie: Movie
    start: str
    screen: str
    seats_left: int
    end: str = ""
    hall: str = ""
    grade: str = ""


def take(shows: list[Show], one_per_movie: bool, count: int) -> list[Show]:
    out: list[Show] = []
    seen: set[str] = set()
    for s in shows:
        k = movie_key(s.movie.name)
        if one_per_movie and k in seen:
            continue
        seen.add(k)
        out.append(s)
        if len(out) == count:
            break
    return out


def pick(shows: list[Show], start: int, end: int | None = None, *, one_per_movie: bool, count: int = COUNT) -> list[Show]:
    """start(분) 이후 회차에서 고른다. end를 주면 그 범위만, 없으면 30분 창에서 모자랄 때 60분, 120분 창."""
    open_ = sorted(
        (s for s in shows if s.seats_left > 0 and to_min(s.start) >= start),
        key=lambda s: (to_min(s.start), s.km),
    )
    limits = [end] if end is not None else [start + w for w in WINDOWS]
    chosen: list[Show] = []
    for limit in limits:
        chosen = take([s for s in open_ if to_min(s.start) <= limit], one_per_movie, count)
        if len(chosen) >= count:
            break
    return chosen
