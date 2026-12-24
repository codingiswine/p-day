"""문장 시나리오 평가.

  uv run python -m eval.run --gold                                    # 채점기 점검. LLM 대신 정답 해석(비용 0)
  uv run --env-file ../.env python -m eval.run --model gpt-5.4-mini   # 실제 LLM. 승인 후에만

정답 해석(gold)으로 돌린 결과와 LLM 해석으로 돌린 결과가 같으면 통과다."""
import argparse
import asyncio
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

from pday.search import Fix, find
from pday.understand import Llm, Understood, openai_llm, to_ask, understand

from .world import load_world

HERE = Path(__file__).parent


def signature(r) -> list:
    if isinstance(r, Fix):
        return ["fix", r.field, bool(r.options)]
    return ["found", [[p.date, p.cinema.id, p.movie.code, p.start, p.screen] for p in r.picks], r.note]


def gold_llm(sc: dict) -> Llm:
    async def llm(_messages):
        return json.dumps(sc["gold"], ensure_ascii=False), 0
    return llm


async def run_one(sc: dict, llm: Llm) -> dict:
    deps = load_world()
    want = signature(await find(to_ask(Understood.model_validate(sc["gold"])), deps))
    t0 = time.perf_counter()
    u, tokens = await understand(sc["text"], deps.now(), llm)
    got = signature(Fix("text", "해석 실패") if u is None else await find(to_ask(u), deps))
    ms = round((time.perf_counter() - t0) * 1000)
    return {
        "id": sc["id"], "type": sc["type"], "pass": got == want,
        "tokens": tokens, "ms": ms, "understood": u.model_dump() if u else None,
        "gold": sc["gold"], "got": got, "want": want,
    }


def summarize(rows: list[dict]) -> dict:
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["type"], []).append(r)
    ms = sorted(r["ms"] for r in rows)
    return {
        "total": len(rows),
        "pass": sum(r["pass"] for r in rows),
        "by_type": {t: {"total": len(rs), "pass": sum(r["pass"] for r in rs)} for t, rs in by.items()},
        "tokens_avg": round(statistics.mean(r["tokens"] for r in rows)),
        "tokens_max": max(r["tokens"] for r in rows),
        "ms_p50": ms[len(ms) // 2],
    }


async def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--gold", action="store_true")
    g.add_argument("--model")
    args = ap.parse_args(argv)

    scenarios = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))
    real = None if args.gold else openai_llm(args.model)
    rows = [await run_one(sc, gold_llm(sc) if args.gold else real) for sc in scenarios]
    summary = summarize(rows)

    for t, s in summary["by_type"].items():
        print(f"{t:10} {s['pass']}/{s['total']}")
    print(f"전체 {summary['pass']}/{summary['total']}  "
          f"토큰 평균 {summary['tokens_avg']} 최대 {summary['tokens_max']}  지연 p50 {summary['ms_p50']}ms")
    for r in rows:
        if not r["pass"]:
            print(f"실패 {r['id']}: 해석 {r['understood']} / 정답 {r['gold']}")

    if not args.gold:
        out = HERE / "results" / f"{datetime.now():%Y%m%dT%H%M}_{args.model}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps({"model": args.model, "summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"저장: {out}")
    return summary


if __name__ == "__main__":
    asyncio.run(main())
