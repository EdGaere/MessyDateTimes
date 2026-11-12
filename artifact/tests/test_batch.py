"""
Tests of batch on a small synthetic tier: the failure classes of in-prompt batching, the latency and cost per value,
the within-family composition of the prompts.

    pytest tests/test_batch.py
"""
from pytest import approx

from messy_datetimes.runners import llm
from messy_datetimes.verbs.batch import batching, failures, key
from messy_datetimes.verbs.score import task_share
from test_score import TIER

RIGHT = {"b1": "2024-10-30", "b2": "2024-10-31T10:00:00+01:00", "b3": "2024-11-01", "b5": "NONE"}


def rows(answers, k, ms=None):
    """one call holding b1, b2, b3, b5 in this order"""
    return {i: {"id": i, "answer": a, "call": 0, "pos": n, "k": k, **({"ms": ms} if ms else {}),
                **({"raw": "", "tokens_in": 400, "tokens_out": 40, "stop": "stop"} if n == 0 else {})}
            for n, (i, a) in enumerate(answers.items())}


def files(batched):
    return {key("m", "random", 1): {"system": "m", "composition": "random", "k": 1, "rows": rows(RIGHT, 1)},
            key("m", "random", 4): {"system": "m", "composition": "random", "k": 4, "rows": rows(batched, 4, ms=25.0)}}


def test_failure_classes():
    # b2 repeats b1's answer; b3 gets the answer b5... no: b3 gets b2's own k = 1 answer; b5 has no line
    batched = {"b1": RIGHT["b1"], "b2": RIGHT["b1"], "b3": RIGHT["b2"], "b5": llm.ALIGN}
    out = batching(TIER, files(batched))
    v = out["systems"][key("m", "random", 4)]
    share = task_share()
    assert {c: v["failures"][c]["values"] for c in v["failures"]} == {"missing": 1, "duplicated": 1, "misaligned": 1}
    assert v["failures"]["missing"]["weighted"] == approx(share["abstention"])
    assert v["failures"]["duplicated"]["weighted"] == approx(share["parsing"] * 0.2)
    assert out["score"]["tasks"]["parsing"][key("m", "random", 4)]["weighted"] == approx(0.6)
    assert out["systems"][key("m", "random", 1)]["failures"]["missing"]["values"] == 0


def test_a_wrong_answer_that_is_the_value_s_own_k1_answer_is_in_no_class():
    own = dict(RIGHT, b3="2024-11-09")
    f = {key("m", "random", 1): {"system": "m", "composition": "random", "k": 1, "rows": rows(own, 1)},
         key("m", "random", 4): {"system": "m", "composition": "random", "k": 4, "rows": rows(own, 4)}}
    assert not any(c["values"] for c in batching(TIER, f)["systems"][key("m", "random", 4)]["failures"].values())


def test_classes_need_the_k1_answers():
    r = rows({"b1": RIGHT["b1"], "b2": RIGHT["b1"], "b3": RIGHT["b3"], "b5": "NONE"}, 4)
    ok = {"b1": True, "b2": False, "b3": True, "b5": True}
    assert failures(r, ok, None, 4) == {}
    assert failures(r, ok, RIGHT, 4) == {"b2": "duplicated"}


def test_latency_and_cost_per_value():
    v = batching(TIER, files(RIGHT), price_in=0.10, price_out=0.50)["systems"][key("m", "random", 4)]
    assert v["ms_per_value"] == approx(25.0)
    assert v["tokens_in_per_value"] == approx(100.0)
    assert v["cost_per_million"] == approx(100 * 0.10 + 10 * 0.50)                    # USD per million values
    v = batching(TIER, files(RIGHT), gpu_hour=0.99)["systems"][key("m", "random", 4)]
    assert v["cost_per_million"] == approx(25.0 / 3.6e6 * 0.99 * 1e6)


def test_family_calls_hold_one_family():
    tier = [{"id": f"r{i}", "family": "abc"[i % 3]} for i in range(30)]
    calls = llm.batched_calls(tier, 4, composition="family")
    assert all(len({r["family"] for r in c}) == 1 for c in calls)
    assert sorted(r["id"] for c in calls for r in c) == sorted(r["id"] for r in tier)
    grouped = llm.batched_calls(tier, 20, composition="family")                       # k above the largest family
    assert [len(c) for c in grouped] == [20, 10]
    order = [r["family"] for c in grouped for r in c]
    assert all(order.count(f) == order[::-1].index(f) * 0 + 10 for f in "abc")
    assert [f for n, f in enumerate(order) if n == 0 or order[n - 1] != f] == list(dict.fromkeys(order))   # each family in one run
