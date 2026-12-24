import re
from dataclasses import dataclass

from .models import Movie


@dataclass(frozen=True)
class MovieMatch:
    movie: Movie | None
    candidates: tuple[Movie, ...] = ()


def _norm(s: str) -> str:
    """"(인피니티비전)어벤져스: 둠스데이" → "어벤져스둠스데이", "듄: 파트 3" → "듄3"."""
    s = re.sub(r"^\([^)]*\)", "", s)
    s = re.sub(r"파트|part", "", s, flags=re.IGNORECASE)
    s = re.sub(r"[^0-9a-z가-힣]", "", s, flags=re.IGNORECASE)
    return s.lower()


def movie_key(name: str) -> str:
    """특별관 이름이 붙어도 같은 영화로 본다."""
    return re.sub(r"\s", "", re.sub(r"^\([^)]*\)", "", name))


def match_movie(query: str, movies: tuple[Movie, ...]) -> MovieMatch:
    q = _norm(query)
    if not q:
        return MovieMatch(None)
    exact = [m for m in movies if _norm(m.name) == q]
    hits = exact or [m for m in movies if q in _norm(m.name) or _norm(m.name) in q]
    # 특별관 이름이 붙은 같은 영화는 일반 상영을 고른다.
    # ponytail: 특별관 회차는 빠진다. 필요하면 같은 이름의 코드를 모두 조회한다.
    plain = [m for m in hits if not m.name.startswith("(")]
    by_name = list({_norm(m.name): m for m in (plain or hits)}.values())
    if len(by_name) == 1:
        return MovieMatch(by_name[0])
    return MovieMatch(None, tuple(by_name[:3]))
