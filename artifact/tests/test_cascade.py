"""
Tests of cascade on a small synthetic tier: the composition, the routed share, the residual, the oracle and the
composed latency.

    pytest tests/test_cascade.py
"""
from pytest import approx, raises

from messy_datetimes.verbs.cascade import cascades, compose, name
from messy_datetimes.verbs.score import task_share
from test_score import TIER

# scored rows: b1 (0.6), b2 (0.2), b3 (0.2) parsing; b5 abstention
PARSER = {"b1": "2024-10-30", "b2": None, "b3": "2024-11-09", "b5": None}             # b3 wrong, kept
MODEL = {"b1": "2024-10-30", "b2": "2024-10-31T10:00:00+01:00", "b3": "2024-11-01", "b5": "2024-01-01"}


def systems():
    return {"p": {"answers": dict(PARSER), "meta": {}}, "m": {"answers": dict(MODEL), "meta": {}}}


def test_compose_takes_the_first_answer_when_there_is_one():
    assert compose(PARSER, MODEL) == {"b1": "2024-10-30", "b2": "2024-10-31T10:00:00+01:00", "b3": "2024-11-09",
                                      "b5": "2024-01-01"}


def test_routed_residual_and_oracle():
    share = task_share()
    out = cascades(TIER, systems(), ["p"], ["m"])
    c, r = out["cascades"][name("p", "m")], out["score"]
    assert c["routed"] == approx(share["parsing"] * 0.2 + share["abstention"])        # b2 and the abstention b5
    assert c["routed_abstention"] == approx(share["abstention"])
    assert c["residual"] == approx(share["parsing"] * 0.2)                            # b3
    assert r["tasks"]["parsing"][name("p", "m")]["weighted"] == approx(0.8)           # b1, b2 right; b3 kept wrong
    assert r["tasks"]["abstention"][name("p", "m")]["weighted"] == approx(0.0)        # the model answers b5
    assert c["oracle"] == approx(share["parsing"] * 1.0 + share["abstention"] * 1.0)  # b3 routed, b5 kept
    assert c["second_on_routed"] == approx(share["parsing"] * 0.2 / c["routed"])


def test_composed_latency_uses_the_routed_rows_when_the_answers_hold_them():
    ms = {"p": dict.fromkeys(PARSER, 1.0), "m": {"b1": 100.0, "b2": 300.0, "b3": 100.0, "b5": 300.0}}
    c = cascades(TIER, systems(), ["p"], ["m"], ms=ms)["cascades"][name("p", "m")]
    assert c["ms_second_routed"] == approx(300.0)
    assert c["ms"] == approx(1.0 + c["routed"] * 300.0)
    c = cascades(TIER, systems(), ["p"], ["m"], first_ms=2.0, second_ms=50.0)["cascades"][name("p", "m")]
    assert c["ms"] == approx(2.0 + c["routed"] * 50.0)


def test_a_first_stage_in_local_time_is_refused():
    s = systems()
    s["p"]["meta"]["local_zone"] = "Europe/Zurich"
    with raises(SystemExit):
        cascades(TIER, s, ["p"], ["m"])
