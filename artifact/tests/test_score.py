"""
Tests of score on a small synthetic tier: the weighted and macro scores, the exclusions, the local-zone rule, the
answers files and the bootstrap.

    pytest tests/test_score.py
"""
import gzip
import io
import json

from pytest import approx, raises

from messy_datetimes.verbs.score import error_class, load_answers, prepare, report, score, task_share, zone_alternatives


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


def test_ambiguous_zone_abbreviation_accepts_any_of_its_offsets():
    label = "2017-01-02T14:31:24-06:00"
    assert set(zone_alternatives("2017-01-02T14:31:24CST", label)) == {"2017-01-02T14:31:24-05:00", "2017-01-02T14:31:24+08:00"}
    assert zone_alternatives("2017-01-02T14:31:24 CET", "2017-01-02T14:31:24+01:00") == ()      # one offset
    assert zone_alternatives("2024-04-19T20:30:00+05:30 IST", "2024-04-19T20:30:00+05:30") == ()  # the offset is written
    assert zone_alternatives("March 22, 2023 IST", "2023-03-22") == ()                           # no time, no offset
    assert zone_alternatives("02 October 2024, 02:45 PMIST", "2024-10-02T14:45:00+05:30")
    tier = [row(1, "A", "parsing", label, 1.0, s="2017-01-02T14:31:24CST")]
    for answer, want in (("2017-01-02T14:31:24+08:00", 1.0), ("2017-01-02T14:31:24-06:00", 1.0),
                         ("2017-01-02T14:31:24+01:00", 0.0), ("2017-01-02T15:31:24+08:00", 0.0), (None, 0.0)):
        assert score(tier, systems({"b1": answer}))["tasks"]["parsing"]["s"]["weighted"] == approx(want), answer


def test_error_classes_and_both_tasks():
    label = "2024-03-04T10:00:00+01:00"
    for answer, want in ((None, "no answer"), ("no date here", "no answer"), ("2024-04-03T10:00:00+01:00", "day/month swap"),
                         ("2023-03-04T10:00:00+01:00", "wrong year"), ("2024-03-05T10:00:00+01:00", "other date"),
                         ("2024-03-04T11:00:00+01:00", "time lost"), ("2024-03-04", "time lost"),
                         ("2024-03-04T10:00:00", "zone lost"), ("The date is 2024-03-04 10:00 +02:00.", "zone wrong")):
        assert error_class(label, answer) == want, answer
    assert error_class("2024-03-04", "2024-03-04T12:00:00") == "time invented"
    assert error_class("NONE", "2024-03-04") == "answered NONE"
    answers = {"b1": "2024-10-30", "b2": "2024-10-31T10:00:00", "b3": None, "b5": "2024-01-01"}
    r = score(TIER, systems(answers), boot=50)
    c = r["classes"]["s"]
    assert c["zone lost"] == approx(0.2) and c["no answer"] == approx(0.2) and sum(c.values()) == approx(0.4)
    share = task_share()
    assert sum(share.values()) == approx(1.0)
    assert r["both"]["s"]["weighted"] == approx(share["parsing"] * 0.6 + share["abstention"] * 0.0)
    lo, hi = r["both"]["s"]["weighted_ci"]
    assert lo <= r["both"]["s"]["weighted"] <= hi
    out = io.StringIO()
    report(r, False, out, show_classes=True)
    assert "BOTH TASKS" in out.getvalue() and "by error class" in out.getvalue()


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


def test_failed_request_is_refused_unless_allowed(tmp_path):
    f = tmp_path / "failed.jsonl"
    f.write_text("".join(json.dumps({"id": r["id"], "answer": None, "error": "ConnectError: [Errno 111] Connection refused"})
                         + "\n" for r in TIER))
    s = load_answers([str(f)], None)
    assert s["failed"]["errors"]["b5"].startswith("ConnectError")
    with raises(SystemExit, match="4 of 4 scored rows hold a failed request, not an answer \\(first: ConnectError"):
        score(TIER, s)
    r = score(TIER, s, allow_missing=True)
    assert r["tasks"]["abstention"]["failed"]["weighted"] == approx(1.0)     # what the refusal guards against


def test_missing_answers_file_is_one_line(tmp_path):
    with raises(SystemExit, match="no answers file .*none.jsonl: an answers file of run, or paper"):
        load_answers([str(tmp_path / "none.jsonl")], None)


def test_report_prints_each_system_name_whole():
    name = "openai-gpt-5.4-mini__direct1_conv_full__lenient_" + "x" * 20
    out = io.StringIO()
    report(score(TIER, {name: {"answers": {"b1": None, "b2": None, "b3": None, "b5": None}, "meta": {}}}), False, out)
    assert f"{name} " in out.getvalue()


def test_no_answer_scores_the_share_of_none_labels(tmp_path, monkeypatch):
    """--no-answer: the system that returns nothing scores each task's share of NONE labels (the paper's row No answer)"""
    import argparse
    from messy_datetimes.verbs import score as verb
    monkeypatch.setattr(verb, "read_tier", lambda tier, data: [dict(r) for r in TIER])
    p = argparse.ArgumentParser(); verb.add_arguments(p)
    out = tmp_path / "s.json"
    assert verb.main(p.parse_args(["--tier", "x", "--no-answer", "--json", str(out)])) == 0
    r = json.loads(out.read_text())
    assert r["systems"] == ["no-answer"]
    assert r["tasks"]["parsing"]["no-answer"]["weighted"] == approx(0.0)
    assert r["tasks"]["abstention"]["no-answer"]["weighted"] == approx(1.0)
    with raises(SystemExit, match="needs --answers"):
        verb.main(p.parse_args(["--tier", "x"]))
