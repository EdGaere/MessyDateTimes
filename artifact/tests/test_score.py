"""
Tests of score on a small synthetic tier: the weighted and macro scores, the exclusions, the local-zone rule, the
answers files and the bootstrap.

    pytest tests/test_score.py
"""
import gzip
import json

from pytest import approx, raises

from messy_datetimes.verbs.score import load_answers, prepare, score


def row(i, family, task, label, weight, pattern=None, excluded=None, s=None):
    return {"id": f"b{i}", "value": s or label, "input": s or label, "label": label, "family": family, "task": task,
            "pattern_id": pattern or i, "excluded": excluded, "score_weight": None if excluded else weight,
            "sample_row_id": i}


TIER = [row(1, "A", "parsing", "2024-10-30", 0.6),
        row(2, "A", "parsing", "2024-10-31T10:00:00+01:00", 0.2),
        row(3, "B", "parsing", "2024-11-01", 0.2),
        row(4, "B", "parsing", "2024-11-02", None, excluded="order_ambiguous"),
        row(5, "C", "abstention", "NONE", 1.0),
        row(6, "CLEAN ISO VARIANT (out of scope)", None, "2024-10-30T10:00:00", None, excluded="clean_iso")]


def systems(answers, meta=None):
    return {"s": {"answers": answers, "meta": meta or {}}}


def test_weighted_and_macro():
    answers = {"b1": "2024-10-30T00:00:00", "b2": "2024-10-31T10:00:00", "b3": None, "b5": None}
    r = score(TIER, systems(answers))
    assert r["rows_scored"] == 4
    assert r["tasks"]["parsing"]["s"]["weighted"] == approx(0.6)          # b2 drops the zone, b3 no answer
    assert r["tasks"]["parsing"]["s"]["macro"] == approx((0.75 + 0.0) / 2)  # family A: 0.6 of 0.8
    assert r["tasks"]["parsing"]["s"]["weighted_nozone"] == approx(0.8)
    assert r["tasks"]["abstention"]["s"]["weighted"] == approx(1.0)


def test_missing_answer_is_an_error_unless_allowed():
    with raises(SystemExit):
        score(TIER, systems({"b1": "2024-10-30"}))
    r = score(TIER, systems({"b1": "2024-10-30"}), allow_missing=True)
    assert r["tasks"]["parsing"]["s"]["weighted"] == approx(0.6)


def test_local_zone():
    assert prepare("2024-10-31T10:00:00", "2024-10-31T10:00:00+01:00", "Europe/Zurich") == "2024-10-31T10:00:00+01:00"
    assert prepare("2024-10-31T10:00:00", "2024-10-31T10:00:00", "Europe/Zurich") == "2024-10-31T10:00:00"
    assert prepare("2024-10-31T10:00:00", "2024-10-31T10:00:00+01:00", None) == "2024-10-31T10:00:00"
    answers = {"b1": None, "b2": "2024-10-31T10:00:00", "b3": None, "b5": None}
    r = score(TIER, systems(answers, {"local_zone": "Europe/Zurich"}))
    assert r["tasks"]["parsing"]["s"]["weighted"] == approx(0.2)


def test_answers_files(tmp_path):
    f = tmp_path / "many.jsonl.gz"
    with gzip.open(f, "wt") as g:
        g.write(json.dumps({"system": "js", "meta": {"local_zone": "Europe/Zurich"}}) + "\n")
        g.write(json.dumps({"system": "js", "id": "b1", "answer": "2024-10-30T00:00:00"}) + "\n")
        g.write(json.dumps({"system": "py", "id": "b1", "answer": None}) + "\n")
    one = tmp_path / "mine.jsonl"
    one.write_text(json.dumps({"id": "b1", "answer": 2024}) + "\n")
    (tmp_path / "mine.jsonl.meta.json").write_text(json.dumps({"system": "mine"}))
    s = load_answers([str(f), str(one)], None)
    assert s["js"]["meta"]["local_zone"] == "Europe/Zurich" and s["js"]["answers"] == {"b1": "2024-10-30T00:00:00"}
    assert s["py"]["answers"] == {"b1": None}
    assert s["mine"]["answers"] == {"b1": "2024"}


def test_bootstrap_intervals_hold_the_estimate():
    answers = {"b1": "2024-10-30", "b2": None, "b3": "2024-11-01", "b5": None}
    r = score(TIER, systems(answers), boot=200)
    lo, hi = r["tasks"]["parsing"]["s"]["weighted_ci"]
    assert lo <= r["tasks"]["parsing"]["s"]["weighted"] <= hi
    assert r["boot"]["B"] == 200
