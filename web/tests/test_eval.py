import json

from eval.run import main, run_one
from eval.world import load_world
from pday.search import Ask, find
from pday.when import TimeRange


async def test_world_matches_spec_example():
    r = await find(Ask(("2026-12-26",), TimeRange(12 * 60), ("건대입구역",)), load_world())
    assert [(p.movie.code, p.start) for p in r.picks] == [("101", "12:10"), ("102", "12:30"), ("103", "12:35")]


async def test_gold_understanding_passes_everything():
    s = await main(["--gold"])
    assert s["total"] == 22 and s["pass"] == 22


async def test_wrong_understanding_fails():
    sc = {"id": "x", "type": "single", "text": "t",
          "gold": {"dates": ["2026-12-26"], "time_from": "12:00", "time_to": None, "places": ["건대"], "movie": None}}

    async def wrong(_messages):
        return json.dumps({**sc["gold"], "dates": ["2026-12-27"]}), 10

    row = await run_one(sc, wrong)
    assert row["pass"] is False and row["tokens"] == 10


async def test_multi_scenarios_need_every_date_and_place():
    # 날짜·장소 하나만 맞혀도 통과하면 여러 날짜·지역 해석을 측정하지 못한다.
    from eval.run import signature
    from pday.understand import Understood, to_ask

    async def sig(gold):
        return signature(await find(to_ask(Understood.model_validate(gold)), load_world()))

    for sc in json.loads(open("eval/scenarios.json", encoding="utf-8").read()):
        if sc["type"] != "multi":
            continue
        want = await sig(sc["gold"])
        for key in ("dates", "places"):
            for v in sc["gold"][key] if len(sc["gold"][key]) > 1 else []:
                partial = {**sc["gold"], key: [x for x in sc["gold"][key] if x != v]}
                assert await sig(partial) != want, (sc["id"], key, v)


def test_travel_compare_flags_short_and_late():
    from eval.travel import compare, pick_spread, stats
    assert compare(10, None) is None
    assert compare(10, 10) == {"diff": 0, "short": False, "late": False}
    assert compare(10, 15) == {"diff": 5, "short": True, "late": False}  # 여유 5분 안
    assert compare(10, 16)["late"]
    s = stats([compare(10, 8), compare(10, 16), compare(10, 12)])
    assert (s["n"], s["short"], s["late"], s["diff_median"], s["diff_max"]) == (3, 2, 1, 2, 6)
    assert [x["km"] for x in pick_spread([{"km": k} for k in (5, 1, 3, 2, 4)], 2)] == [1, 3]
