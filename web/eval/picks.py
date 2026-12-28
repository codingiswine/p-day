"""추천 품질 평가. 지금 규칙(가까운 5곳, 30→60→120분 창, 거리 어림 이동 시간)이 고른 3개를
20km 안 모든 극장·모든 회차를 다 따진 정답과 비교한다. OpenAI·TMAP은 부르지 않는다.

  uv run --env-file ../.env python -m eval.picks --before 8e85e53
  uv run --env-file ../.env python -m eval.picks --before 52c9bf8 --movie 오디세이   # 상영관이 적은 영화 추가

- 정답: 그 날짜에 도착할 수 있고(오늘이면 거리 어림 이동 시간 + 여유 5분) 좌석이 남은 회차 중
  가장 빨리 시작하는 것, 같으면 가까운 것. 정답 기준도 이 규칙과 같은 어림값을 쓴다는 한계가 있다.
- 롯데 응답은 실행 중 메모리에만 두고, --before 커밋의 코드와 지금 코드에 똑같이 넣는다.
  결과 파일에는 집계와 사례별 판정만 남기고 극장·회차 값은 남기지 않는다.
"""
import argparse
import asyncio
import importlib
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import httpx

import pday
from pday.geo import SPARE, estimate_travel, haversine_km
from pday.match import match_movie, movie_key
from pday.models import Ambiguous, Point
from pday.when import to_min

HERE = Path(__file__).parent
PLACES = (
    "잠실역", "건대입구역", "강남역", "홍대입구역", "신촌역", "노원역", "영등포역", "청량리역",
    "수원역", "정발산역", "김포공항", "부평역",
    "부산 서면역", "대구 반월당역", "광주 상무역", "대전역", "울산 삼산동", "전주역", "춘천역", "제주시청",
)
MAX_KM = 20
GAP = 0.3  # 롯데 요청 사이 간격(초)


def load_before(commit: str, tmp: Path):
    """--before 커밋의 web/pday를 pday_before 패키지로 꺼낸다(패키지 안은 상대 import만 쓴다)."""
    root = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
    tar = subprocess.run(["git", "-C", root, "archive", commit, "web/pday"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(tmp)], input=tar, check=True)
    shutil.move(str(tmp / "web" / "pday"), str(tmp / "pday_before"))
    sys.path.insert(0, str(tmp))
    return importlib.import_module("pday_before")


class Recorder:
    """롯데 응답을 한 번만 받아 두 버전에 같은 값으로 준다. 영화 코드 조회는 전체 영화 응답에서 걸러 만든다."""

    def __init__(self, client: httpx.AsyncClient, real_post):
        self.client, self.real_post, self.raw, self.calls = client, real_post, {}, 0

    async def _get(self, method: str, extra: dict) -> dict:
        key = json.dumps([method, extra], ensure_ascii=False, sort_keys=True)
        if key not in self.raw:
            self.raw[key] = await self.real_post(self.client, method, extra)
            self.calls += 1
            await asyncio.sleep(GAP)
        return self.raw[key]

    async def post(self, _client, method: str, extra: dict) -> dict:
        code = extra.get("representationMovieCode")
        if method != "GetPlaySequence" or not code:
            return await self._get(method, extra)
        whole = await self._get(method, {**extra, "representationMovieCode": ""})
        items = [s for s in ((whole.get("PlaySeqs") or {}).get("Items") or []) if str(s["RepresentationMovieCode"]) == code]
        return {**whole, "PlaySeqs": {"Items": items}}


def reachable(start: str, km: float, now_min: int) -> bool:
    return to_min(start) >= now_min + estimate_travel(km).minutes + SPARE


async def oracle(case: dict, deps, home, now_min: int, today: str):
    """20km 안 모든 극장·회차에서 정답 하나. 없으면 None."""
    o = Point(*case["origin"])
    want = match_movie(case["movie"], home.movies).movie if case["movie"] else None
    start = max(case["start"], now_min) if case["date"] == today else case["start"]
    best = None
    ranked = sorted(home.cinemas, key=lambda c: haversine_km(o, c))
    for rank, c in enumerate(ranked, 1):
        km = haversine_km(o, c)
        if km > MAX_KM:
            break
        for s in await deps.seqs(c.id, case["date"], ""):
            if s.seats_left <= 0 or to_min(s.start) < start:
                continue
            if want and movie_key(s.movie.name) != movie_key(want.name):
                continue
            if case["date"] == today and not reachable(s.start, km, now_min):
                continue
            k = (to_min(s.start), km)
            if best is None or k < best[0]:
                best = (k, c.id, s.start, rank)
    return best


async def run_version(pkg, case: dict, client, now: datetime):
    deps = pkg.deps.real_deps(client)
    deps.now = lambda: now
    ask = pkg.search.Ask((case["date"],), pkg.when.TimeRange(case["start"]), (), pkg.models.Point(*case["origin"]), case["movie"])
    return await pkg.search.find(ask, deps)


def judge(r, best, case: dict, now_min: int, today: str) -> dict:
    picks = list(getattr(r, "picks", ()) or ())
    same_day = [p for p in picks if p.date == case["date"]]
    unreachable = sum(1 for p in same_day if p.date == today and not reachable(p.start, p.km, now_min))
    ok = [p for p in same_day if p.date != today or reachable(p.start, p.km, now_min)]
    hit = best is not None and any((p.cinema.id, p.start) == (best[1], best[2]) for p in ok)
    late = None
    if best is not None and not hit and ok:
        late = min(to_min(p.start) for p in ok) - best[0][0]
    return {"empty": not picks, "other_day": bool(picks) and not same_day, "picks": len(picks),
            "unreachable": unreachable, "has_answer": best is not None, "hit": hit, "late_min": late,
            "answer_rank": best[3] if best is not None and not hit else None}  # 놓친 정답 극장이 거리순 몇 번째인지


def summary(rows: list[dict]) -> dict:
    answered = [r for r in rows if r["has_answer"]]
    lates = [r["late_min"] for r in answered if r["late_min"] is not None]
    return {
        "cases": len(rows),
        "empty": sum(r["empty"] for r in rows),
        "other_day": sum(r["other_day"] for r in rows),
        "unreachable_picks": sum(r["unreachable"] for r in rows),
        "picks": sum(r["picks"] for r in rows),
        "with_answer": len(answered),
        "hit": sum(r["hit"] for r in answered),
        "missed": len(answered) - sum(r["hit"] for r in answered),
        "late_min_median": statistics.median(lates) if lates else None,
        "late_min_max": max(lates) if lates else None,
        "missed_beyond_near5": sum(1 for r in answered if not r["hit"] and r["answer_rank"] > 5),
    }


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", required=True, help="비교할 이전 커밋")
    ap.add_argument("--movie", action="append", default=[], help="사례에 더할 영화(상영관이 적은 영화 등). 여러 번 쓸 수 있다")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        before = load_before(args.before, Path(tmp))
        versions = {"before": before, "after": pday}
        for name in ("deps", "search", "when", "models", "clients.lotte"):
            for pkg in versions.values():
                importlib.import_module(f"{pkg.__name__}.{name}")

        async with httpx.AsyncClient() as client:
            rec = Recorder(client, pday.clients.lotte._post)
            for pkg in versions.values():
                pkg.clients.lotte._post = rec.post
                pkg.clients.lotte.clear_cache()
            deps = pday.deps.real_deps(client)
            now = datetime.now().replace(second=0, microsecond=0)
            now_min, today = now.hour * 60 + now.minute, now.date().isoformat()
            home = await deps.home()
            tomorrow = home.dates[1]
            plain = [m.name for m in home.movies if not m.name.startswith("(")]  # 예매율 높은 순

            origins = {}
            for place in PLACES:
                p = await deps.geocode(place)
                if p is None or isinstance(p, Ambiguous):
                    print(f"건너뜀: {place} ({'여러 곳' if p else '못 찾음'})")
                    continue
                origins[place] = (p.lat, p.lng)

            times = [("today+10", today, now_min + 10), ("today+60", today, now_min + 60), ("tomorrow19", tomorrow, 19 * 60)]
            # 예매율 1위, 영화 없음, 그리고 특별관 이름이 따로 있는 영화(3번 수정 확인용)
            special = next((re.sub(r"^\([^)]*\)", "", m.name) for m in home.movies if m.name.startswith("(")), None)
            third = special if special and special != plain[0] else plain[1]
            movies = [plain[0], None, third] + args.movie
            cases = [
                {"id": f"{place}|{label}|{movie or 'any'}", "origin": xy, "date": date, "start": start, "movie": movie}
                for place, xy in origins.items() for label, date, start in times for movie in movies
                if start < 24 * 60
            ]

            rows = {"before": [], "after": []}
            for i, case in enumerate(cases, 1):
                best = await oracle(case, deps, home, now_min, today)
                for name, pkg in versions.items():
                    r = await run_version(pkg, case, client, now)
                    rows[name].append({"id": case["id"], **judge(r, best, case, now_min, today)})
                if i % 20 == 0:
                    print(f"{i}/{len(cases)} 사례, 롯데 요청 {rec.calls}회")

    out = {
        "run_at": now.isoformat(timespec="minutes"), "before": args.before, "movies": movies,
        "lotte_calls": rec.calls, "places": len(origins),
        "summary": {k: summary(v) for k, v in rows.items()}, "rows": rows,
    }
    (HERE / "results").mkdir(exist_ok=True)
    path = HERE / "results" / f"{now:%Y%m%dT%H%M}_picks.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out["summary"], ensure_ascii=False, indent=1))
    print(f"저장: {path.relative_to(HERE.parent)}")


if __name__ == "__main__":
    asyncio.run(main())
