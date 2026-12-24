"""테스트용 가짜 외부 조회."""
from datetime import datetime

from pday.deps import Deps
from pday.models import LotteHome


def fake_deps(home: LotteHome, seqs=None, places=None, now=datetime(2026, 12, 22, 10, 0),
              car=None, walk=None, transit=None, calls=None) -> Deps:
    """seqs: (지점 id, 날짜, 영화 코드) → PlaySeq 목록. places: 위치 글자 → Place. calls: seqs 호출 기록."""
    async def _home():
        return home

    async def _seqs(cinema_id, date, code):
        if calls is not None:
            calls.append((cinema_id, date, code))
        return tuple(seqs(cinema_id, date, code)) if seqs else ()

    async def _geocode(text):
        return (places or {}).get(text)

    async def _car(a, b):
        return car

    async def _walk(a, b):
        return walk

    async def _transit(a, b):
        return transit

    return Deps(_home, _seqs, _geocode, _car, _walk, _transit, lambda: now)
