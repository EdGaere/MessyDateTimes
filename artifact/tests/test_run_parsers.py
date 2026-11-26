"""
Tests of `messy-datetimes run` on the parsers: the answers file and its meta, and the paper's settings (the fixed
reference time 2026-10-18T09:00:00+02:00 and TZ Europe/Zurich), on the Python parsers installed here. The Node, JVM
and DataPrep back ends run only where their runtimes are configured (the Docker image: MESSY_DATETIMES_* variables).

    pytest tests/test_run_parsers.py
"""
import importlib.util
import json
import os

from pytest import mark, raises, skip

from messy_datetimes.cli import main
from messy_datetimes.runners.parsers import classpath, run_parser

PAPER_NOW_MS = 1792306800000          # 2026-10-18T07:00:00Z


def have(module):
    return importlib.util.find_spec(module) is not None


def tier(tmp_path, inputs):
    p = tmp_path / "tiny.jsonl"
    p.write_text("".join(json.dumps({"id": f"t{i}", "input": s}) + "\n" for i, s in enumerate(inputs)))
    return p


def run(tmp_path, system, inputs, *extra):
    out = tmp_path / f"a_{system}.jsonl"
    assert main(["run", "--system", system, "--tier", str(tier(tmp_path, inputs)), "--out", str(out), *extra]) == 0
    answers = [json.loads(l) for l in open(out)]
    meta = json.load(open(str(out) + ".meta.json"))
    return answers, meta


@mark.skipif(not have("dateutil"), reason="python-dateutil not installed")
def test_answers_file_and_meta(tmp_path):
    answers, meta = run(tmp_path, "dateutil", ["13-10-2025", "no date here", "March 2024"])
    assert [a["id"] for a in answers] == ["t0", "t1", "t2"]
    assert all(a["system"] == "dateutil-null" and a["ms"] >= 0 for a in answers)
    assert answers[0]["answer"] == "2025-10-13T00:00:00"
    assert answers[1]["answer"] is None
    # a missing day is taken from the reference day, 2026-10-18 (dateutil's default: the reference day at midnight)
    assert answers[2]["answer"] == "2024-03-18T00:00:00"
    assert meta["system"] == "dateutil-null" and meta["rows"] == 3 and meta["timezone"] == "Europe/Zurich"
    assert meta["settings"]["reference_time_ms"] == PAPER_NOW_MS
    assert "local_zone" not in meta                      # dateutil answers what the string says, no local time


@mark.skipif(not have("dateparser"), reason="dateparser not installed")
def test_dateparser_strict_refuses_a_partial_date(tmp_path):
    answers, _ = run(tmp_path, "dateparser-strict", ["March 2024", "5 March 2024"])
    assert answers[0]["answer"] is None
    assert answers[1]["answer"] == "2024-03-05T00:00:00"
    answers, _ = run(tmp_path, "dateparser", ["March 2024"])
    assert answers[0]["answer"].startswith("2024-03-18")   # the reference day fills the missing day


@mark.skipif(not have("dateutil"), reason="python-dateutil not installed")
def test_limit_and_clock(tmp_path):
    answers, meta = run(tmp_path, "dateutil-fuzzy", ["on 13-10-2025", "x", "y"], "--limit", "1", "--now", "clock")
    assert len(answers) == 1 and answers[0]["answer"] == "2025-10-13T00:00:00"
    assert meta["settings"]["reference_time"] is None


def test_prompt_is_for_models(tmp_path):
    try:
        main(["run", "--system", "dateutil", "--tier", str(tier(tmp_path, ["1"])), "--prompt", "direct1"])
    except SystemExit as e:
        assert "parser" in str(e)
    else:
        raise AssertionError("a parser run with --prompt must fail")


def test_classpath_wildcards_expand_sorted(tmp_path):
    for n in ("b.jar", "a.jar", "c.txt"):
        (tmp_path / n).write_text("")
    assert classpath(f"/x/classes:{tmp_path}/*") == f"/x/classes:{tmp_path}/a.jar:{tmp_path}/b.jar"


@mark.skipif(not os.environ.get("MESSY_DATETIMES_JVM_CLASSPATH"), reason="JVM runners not configured")
def test_jvm_natty_answers_in_local_time():
    out = run_parser("natty-null", ["2022년 12월 13일 5:50 오전", "16 September 2022"], PAPER_NOW_MS, "Europe/Zurich")
    assert out[0][0] == "2026-10-18T05:50:00"            # the paper's answer: the date not read, the reference day kept
    assert out[1][0] == "2022-09-16"                     # no time in the value: Natty's inferred time is not returned


@mark.skipif(not os.environ.get("NODE_PATH"), reason="Node runner not configured")
def test_node_jsdate():
    out = run_parser("jsdate-null", ["2024-01-01T10:00:00Z", "nonsense"], PAPER_NOW_MS, "Europe/Zurich")
    assert out[0][0] == "2024-01-01T11:00:00" and out[1][0] is None   # the instant read back in Zurich time (CET)


def test_unknown_system_names_the_closest(tmp_path):
    with raises(SystemExit, match=r"unknown system 'dateparsr' \(did you mean dateparser.*messy-datetimes parsers: .*"
                                  r"messy-datetimes models: "):
        main(["run", "--system", "dateparsr", "--tier", str(tier(tmp_path, ["13-10-2025"]))])


def test_missing_tier_file_is_one_line(tmp_path):
    with raises(SystemExit, match="no tier .*none.jsonl: gold, silver, bronze, contamination-original, contamination-rewritten, or a file in the tiers' layout"):
        main(["run", "--system", "dateutil", "--tier", str(tmp_path / "none.jsonl")])


@mark.skipif(not have("fuzzydate"), reason="fuzzy-date not installed")
def test_fuzzydate_panics_are_one_summary_line(tmp_path, capfd):
    answers, meta = run(tmp_path, "fuzzydate", ["2019년 1월 5일 7:56 오전", "3月 4, 2024 4 午前", "2024-10-30"],
                        "--warmup", "1")
    err = capfd.readouterr().err
    assert [a["answer"] is None for a in answers] == [True, True, False]
    assert "panicked" not in err and "RUST_BACKTRACE" not in err
    assert ("fuzzydate-null: 2 of 3 values made fuzzydate's Rust core panic, no answer (as in the paper's runs); "
            "the first, '2019년 1월 5일 7:56 오전': end byte index 7 is not a char boundary") in err
