"""world.json을 Deps로 바꾼다. 외부 API를 부르지 않는다."""
import json
import re
from datetime import datetime
from pathlib import Path

from pday.deps import Deps
from pday.models import Cinema, LotteHome, Movie, Place, PlaySeq

HERE = Path(__file__).parent
NOW = datetime(2026, 12, 26, 9, 0)  # 토요일 오전 9시


def load_world(path: Path = HERE / "world.json") -> Deps:
    w = json.loads(path.read_text(encoding="utf-8"))
    movies = {m["code"]: Movie(m["code"], m["name"]) for m in w["movies"]}
    home = LotteHome(tuple(Cinema(**c) for c in w["cinemas"]), tuple(movies.values()), tuple(w["dates"]))
    places = {re.sub(r"\s", "", k): Place(**v) for k, v in w["places"].items()}

    async def _home():
        return home

    async def _seqs(cinema_id, date, code):
        rows = w["shows"].get(cinema_id, {}).get(date, [])
        seqs = [
            PlaySeq(start, end, screen, seats, 100, None if code else movies[mc])
            for mc, start, end, screen, seats in rows
            if not code or mc == code
        ]
        return tuple(sorted(seqs, key=lambda s: s.start))

    async def _geocode(text):
        return places.get(re.sub(r"\s", "", text))

    async def _none(a, b):
        return None

    return Deps(_home, _seqs, _geocode, _none, _none, _none, lambda: NOW)
