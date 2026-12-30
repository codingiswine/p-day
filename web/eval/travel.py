"""이동 시간 어림값 검증. 추천이 쓰는 거리 어림(pday.geo.estimate_travel)을 TMAP 실제 경로 시간과 비교한다.
OpenAI는 부르지 않는다. TMAP 호출은 MAX_CALLS로 막아 무료 한도(자동차·도보 하루 1,000건, 대중교통 10건) 안에서 끝낸다.

  uv run --env-file ../.env python -m eval.travel                # 자동차·도보만
  uv run --env-file ../.env python -m eval.travel --transit 8    # 대중교통 표본 8건 추가(하루 10건 한도)

- 쌍: 장소 20곳(picks.py와 같음) × 가까운 롯데시네마 5곳(20km 안).
- 비교: 어림 수단이 도보면 TMAP 도보, 차면 TMAP 자동차 시간. 어림값보다 실제가 여유(SPARE 5분)보다
  더 길면 "늦음" = 추천이 못 가는 회차를 고를 수 있다.
- TMAP 자동차 시간은 호출 시각의 교통 상황이다. 실행 시각을 결과에 남긴다.
- TMAP 약관상 받은 값은 24시간 넘게 보관하지 않으므로 결과 파일에는 집계만 남긴다.
"""
import argparse
import asyncio
import json
import statistics
from datetime import datetime
from pathlib import Path

import httpx

from pday.deps import real_deps
from pday.geo import CAR_KMH, SPARE, estimate_travel, haversine_km, round_half_up
from pday.models import Ambiguous, Point

from .picks import MAX_KM, PLACES

HERE = Path(__file__).parent
NEAR = 5
WALK_KM = 3  # 이 안이면 도보도 측정한다(어림이 도보로 바뀌는 경계 1.15km 양쪽)
MAX_CALLS = 200
MAX_TRANSIT = 10
GAP = 0.2  # TMAP 요청 사이 간격(초)


def compare(est_min: int, actual_min: int | None) -> dict | None:
    if actual_min is None:
        return None
    diff = actual_min - est_min  # +면 어림이 짧게 잡음
    return {"diff": diff, "short": diff > 0, "late": diff > SPARE}


def stats(rows: list[dict]) -> dict:
    diffs = [r["diff"] for r in rows]
    if not diffs:
        return {"n": 0}
    return {
        "n": len(diffs),
        "short": sum(r["short"] for r in rows),  # 어림보다 실제가 김(여유 5분을 깎아 먹음)
        "late": sum(r["late"] for r in rows),  # 여유 5분으로도 못 메움 = 시작 뒤 도착
        "diff_median": statistics.median(diffs),
        "diff_max": max(diffs),
        "diff_min": min(diffs),
    }


def fit(pairs: list[dict]) -> list[dict]:
    """후보 식(도로 배수, km/h, 더하는 분)마다 "늦음" 수와 실제보다 길게 잡은 분(놓치는 회차가 늘어남)."""
    out = []
    for ratio in (1.3, 1.4):
        for kmh in (20, 25):
            for add in (5, 8, 10):
                d = [pr["car"].minutes - (round_half_up(pr["km"] * ratio / kmh * 60) + add) for pr in pairs]
                out.append({"ratio": ratio, "kmh": kmh, "add": add, "late": sum(x > SPARE for x in d),
                            "over_median": statistics.median(-x for x in d)})
    return out


def pick_spread(items: list, n: int) -> list:
    """거리순으로 고르게 n개."""
    if n <= 0 or not items:
        return []
    items = sorted(items, key=lambda x: x["km"])
    step = len(items) / min(n, len(items))
    return [items[int(i * step)] for i in range(min(n, len(items)))]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--transit", type=int, default=0, help=f"대중교통 표본 수(최대 {MAX_TRANSIT})")
    args = ap.parse_args()
    if not 0 <= args.transit <= MAX_TRANSIT:
        ap.error(f"--transit은 0~{MAX_TRANSIT}")

    calls = {"car": 0, "walk": 0, "transit": 0}

    async def call(kind: str, fn, a, b):
        if sum(calls.values()) >= MAX_CALLS:
            raise SystemExit(f"TMAP 호출 상한 {MAX_CALLS}건에 닿아 멈춤")
        calls[kind] += 1
        r = await fn(a, b)
        await asyncio.sleep(GAP)
        return r

    async with httpx.AsyncClient() as client:
        deps = real_deps(client)
        now = datetime.now().replace(second=0, microsecond=0)
        home = await deps.home()
        pairs = []
        for place in PLACES:
            p = await deps.geocode(place)
            if p is None or isinstance(p, Ambiguous):
                print(f"건너뜀: {place}")
                continue
            o = Point(p.lat, p.lng)
            near = sorted(home.cinemas, key=lambda c: haversine_km(o, c))[:NEAR]
            pairs += [{"place": place, "rank": i, "origin": o, "cinema": c, "km": haversine_km(o, c)}
                      for i, c in enumerate(near, 1) if haversine_km(o, c) <= MAX_KM]

        car_rows, walk_rows, out_rows = [], [], []
        ratios, speeds, need_extra = [], [], []
        for pr in pairs:
            est = estimate_travel(pr["km"])
            car = await call("car", deps.car, pr["origin"], pr["cinema"])
            walk = await call("walk", deps.walk, pr["origin"], pr["cinema"]) if pr["km"] <= WALK_KM else None
            pr["est"], pr["car"] = est, car
            if car:
                ratios.append(car.km / pr["km"] if pr["km"] > 0.3 else None)
                if car.km >= 1:
                    speeds.append(car.km / car.minutes * 60)
                # 지금 식(도로 1.3배, CAR_KMH)에 무엇을 더해야 실제 자동차 시간이 되나
                need_extra.append(car.minutes - round_half_up(pr["km"] * 1.3 / CAR_KMH * 60))
            actual = (walk.minutes if walk else None) if est.mode == "walk" else (car.minutes if car else None)
            c = compare(est.minutes, actual)
            if c:
                (walk_rows if est.mode == "walk" else car_rows).append(c)
                out_rows.append(c)
            if walk:
                cw = compare(est.walk_minutes, walk.minutes)
                if cw:
                    pr["walk_cmp"] = cw
            print(f"{pr['place']:>8} #{pr['rank']} {pr['km']:5.1f}km 어림 {est.mode} {est.minutes:3}분 "
                  f"| 차 {car.minutes if car else '-':>3} 도보 {walk.minutes if walk else '-':>3}")

        transit_rows = []
        car_pairs = [pr for pr in pairs if pr["est"].mode == "car"]
        for pr in pick_spread(car_pairs, args.transit):
            routes = await call("transit", deps.transit, pr["origin"], pr["cinema"])
            if routes:
                best = min(r.minutes for r in routes)
                c = compare(pr["est"].minutes, best)
                transit_rows.append(c)
                print(f"대중교통 {pr['place']:>8} #{pr['rank']} {pr['km']:5.1f}km 어림 {pr['est'].minutes}분 | 대중교통 {best}분")

    late = [pr for pr in pairs if pr["car"] and pr["est"].mode == "car" and pr["car"].minutes - pr["est"].minutes > SPARE]
    for pr in late:
        print(f"늦음: {pr['place']} #{pr['rank']} {pr['km']:.1f}km 어림 {pr['est'].minutes}분 | 차 {pr['car'].minutes}분")
    walk_est_rows = [pr["walk_cmp"] for pr in pairs if "walk_cmp" in pr]
    ratios = [r for r in ratios if r]
    out = {
        "run_at": now.isoformat(timespec="minutes"),
        "pairs": len(pairs), "places": len({p["place"] for p in pairs}), "tmap_calls": calls,
        "spare_min": SPARE,
        "vs_used_mode": stats(out_rows),  # 추천이 실제로 쓰는 값(도보 또는 차) 기준
        "vs_used_mode_car": stats(car_rows),
        "vs_used_mode_walk": stats(walk_rows),
        "walk_estimate_vs_tmap_walk": stats(walk_est_rows),  # 화면에 보여 주는 "걸어서 N분"
        "car_estimate_vs_transit": stats(transit_rows),  # 차가 없는 사람 기준
        "road_ratio_median": statistics.median(ratios) if ratios else None,  # TMAP 도로 거리 / 직선거리
        "car_kmh_median": statistics.median(speeds) if speeds else None,
        "car_formula_fit": fit([pr for pr in pairs if pr["car"] and pr["est"].mode == "car"]),
        "car_extra_needed": ({"median": statistics.median(need_extra), "max": max(need_extra),
                              "p90": sorted(need_extra)[int(len(need_extra) * 0.9) - 1]} if need_extra else None),
    }
    (HERE / "results").mkdir(exist_ok=True)
    path = HERE / "results" / f"{now:%Y%m%dT%H%M}_travel.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"저장: {path.relative_to(HERE.parent)}")


if __name__ == "__main__":
    asyncio.run(main())
