"""
Tests of the deterministic column inferrers (messy_datetimes.inferrers), the infer verb and the column tier's scores
(messy_datetimes.column_scores), on synthetic columns: no data needed. A system whose library (or Rscript) is missing
is skipped.

    pytest tests/test_inferrers.py
"""
import gzip
import json
import os
import shutil
import time

from pytest import approx, importorskip, mark, raises, skip

from messy_datetimes.column_scores import score_columns
from messy_datetimes.inferrers import Inferrer, iso, rscript

ISO_ZONE = ["2023-01-11T10:38:00+01:00", "2023-07-11T10:38:00+02:00", "2023-03-02T08:00:00+01:00"]
DOTTED = ["13.03.2021 18:30", "14.03.2021 09:05", "01.04.2021 12:00"]
TIMES = ["23:34", "10:00", "07:15"]


def run(system, k, held):
    with Inferrer.open(system) as inf:
        return inf.run(k, held)


def need(system):
    """skip the test when the system's library (or Rscript) is missing"""
    if system == "lubridate":
        if shutil.which(rscript()) is None:
            skip("no Rscript")
        return
    importorskip({"hi-dateinfer": "hidateinfer", "pandas": "pandas", "pandas-utc": "pandas", "polars": "polars",
                  "duckdb": "duckdb"}[system])


def test_iso_writes_dates_and_datetimes_only():
    from datetime import date, datetime, time, timezone
    assert iso(datetime(2023, 1, 11, 9, 38, tzinfo=timezone.utc)) == "2023-01-11T09:38:00+00:00"
    assert iso(date(2023, 1, 11)) == "2023-01-11"
    assert iso(time(23, 34)) is None and iso("2023-01-11") is None and iso(2023) is None and iso(None) is None


@mark.parametrize("system", ["pandas-utc", "polars", "duckdb", "lubridate"])
def test_an_iso_column_with_offsets_is_read_as_instants(system):
    need(system)
    r = run(system, ISO_ZONE[:2], ISO_ZONE[2:])
    from messy_datetimes.comparator import compare
    assert compare("2023-03-02T08:00:00+01:00", r.answers[0]), (system, r)


def test_pandas_default_raises_on_offsets_that_differ_and_answers_nothing():
    importorskip("pandas")
    r = run("pandas", ISO_ZONE[:2], ISO_ZONE[2:])
    assert r.answers == [None] and "Mixed timezones" in r.detail["raised"]


def test_pandas_reads_with_the_first_values_format():
    importorskip("pandas")
    r = run("pandas-utc", ["2023-01-11", "garbage"], ["2023-02-01", "11.01.2023"])
    assert r.answers[0].startswith("2023-02-01") and r.answers[1] is None
    assert r.detail["format"] == "%Y-%m-%d"


def test_polars_types_on_the_k_values_only():
    importorskip("polars")
    r = run("polars", ["2023-01-11", "2023-01-12"], ["2023-02-01", "11.01.2023"])
    assert r.answers == ["2023-02-01", None] and r.detail["type"] == "Date"
    r = run("polars", ["2023-01-11", "Jan 3 2023"], ["2023-02-01"])               # mixed k values: text
    assert r.answers == [None] and r.detail["type"] == "String"
    r = run("polars", ["2023-01-11", "2023-01-12"], ["0000-01-01"])                # a year Python cannot hold
    assert r.answers == ["0000-01-01"]
    r = run("polars", ISO_ZONE[:2], ["2023-03-02T08:00:00.25+01:00"])
    assert r.answers == ["2023-03-02T07:00:00.250+00:00"]


def test_duckdb_types_on_the_whole_file():
    importorskip("duckdb")
    r = run("duckdb", ["2023-01-11", "2023-01-12"], ["2023-02-01"])
    assert r.answers == ["2023-02-01"] and r.detail["type"] == "DATE"
    r = run("duckdb", ["2023-01-11", "2023-01-12"], ["2023-02-01", "11.01.2023"])   # one held-out value spoils it:
    assert r.answers == [None, None] and r.detail["date_format"] == "%d.%m.%Y"     # its format wins, the read fails
    assert r.detail["raised"].startswith("ConversionException")
    r = run("duckdb", ["2023-01-11", "Jan 3 2023"], ["2023-02-01"])                 # or the column is text
    assert r.answers == [None] and r.detail["type"] == "VARCHAR"
    r = run("duckdb", ["13/03/2021", "14/03/2021"], ["01/04/2021"])                 # day first, from the 13 and 14
    assert r.answers == ["2021-04-01"]
    r = run("duckdb", ISO_ZONE[:2], ["2023-03-02T08:00:00.25+01:00"])
    assert r.answers == ["2023-03-02T07:00:00.250000+00:00"]
    r = run("duckdb", ["2023-01-11T10:38:00", "2023-01-12T10:38:00"], ["0001-01-02T00:00:00"])
    assert r.answers == ["0001-01-02T00:00:00.000000"]


@mark.parametrize("system", ["polars", "duckdb", "lubridate"])
def test_a_time_alone_is_no_answer(system):
    need(system)
    assert run(system, TIMES[:2], TIMES[2:]).answers == [None]


@mark.parametrize("system", ["pandas", "hi-dateinfer"])
def test_a_time_alone_becomes_a_datetime(system):
    need(system)
    assert run(system, TIMES[:2], TIMES[2:]).answers[0] is not None      # a default date is invented


def test_dateparser_reads_each_value_once_and_no_k_values():
    importorskip("dateparser")
    with Inferrer.open("dateparser") as inf:
        a = inf.run(["garbage"], ["13.03.2021 18:30", "23:34"])
        b = inf.run(DOTTED, ["13.03.2021 18:30"])                  # other k values, the same answer, read once
    assert a.answers == ["2021-03-13T18:30:00", "2026-10-18T23:34:00"]   # a time alone: the paper's reference date
    assert b.answers == a.answers[:1] and b.detail == {"read_now": 0, "reused": 1} and a.infer_s == 0.0
    with Inferrer.open("dateparser-strict") as inf:
        assert inf.run([], ["13.03.2021 18:30", "23:34"]).answers == ["2021-03-13T18:30:00", None]


def test_hidateinfer_infers_one_strptime_format():
    importorskip("hidateinfer")
    r = run("hi-dateinfer", ["Tue, 29 Aug 2023 22:26:28 +0530", "Wed, 30 Aug 2023 08:01:02 +0200"],
            ["Thu, 31 Aug 2023 10:00:00 +0000", "2023-08-31"])
    assert r.detail["format"] == "%a, %d %b %Y %H:%M:%S %z" and r.answers == ["2023-08-31T10:00:00+00:00", None]
    assert run("hi-dateinfer", DOTTED[:2], DOTTED[2:]).answers == [None]          # it reads 13.03.2021 as %d.%y.%Y


@mark.parametrize("tz", ["UTC", "America/New_York"])
def test_hidateinfer_reads_the_papers_zone_names_on_any_machine(tz, monkeypatch):
    importorskip("hidateinfer")
    monkeypatch.setenv("TZ", tz)
    time.tzset()
    k = ["2023-12-30CET17:03", "2022-11-25CET20:32"]
    assert run("hi-dateinfer", k, ["2020-12-11CET10:05"]).answers == ["2020-12-11T10:05:00"]
    assert os.environ["TZ"] == tz                                                  # put back


def test_lubridate_trains_on_the_k_values():
    need("lubridate")
    r = run("lubridate", ["03/04/2021", "25/12/2020"], ["01/02/2020", "2020-01-02", "Tue, 29 Aug 2023"])
    assert r.answers[0].startswith("2020-02-01T00:00:00") and r.answers[1:] == [None, None]
    assert r.detail["formats"][0].startswith("%d/")
    with raises(ValueError):
        run("lubridate", ["a\nb"], ["x"])


# ---- the verb and the scores, on a synthetic column tier
def tier_rows():
    rows = []
    cols = {"m1-s1-000": ("m1", 0.75, ["2023-01-1%d" % i for i in range(3)], [("2023-02-01", "2023-02-01"),
                                                                                ("2023-02-02", "2023-02-02"),
                                                                                ("10:00", "NONE")]),
            "m1-s1-001": ("m1", 0.25, ["Jan 3 2023"], [("Feb 4 2023", "2023-02-04"), ("23:00", "NONE")])}
    for cid, (cell, w, prompt, held) in cols.items():
        for pos, (s, label) in enumerate(held):
            rows.append({"id": f"{cid}-h{pos}", "input": s, "label": label, "family": "f",
                         "task": "abstention" if label == "NONE" else "parsing", "column_id": cid, "cell": cell,
                         "m": 1, "scope": "none", "seed": 1, "role": "held_out", "position": pos,
                         "held_out_count": len(held), "column_weight": w, "excluded": None})
        for pos, s in enumerate(prompt):
            rows.append({"id": f"{cid}-p{pos}", "input": s, "label": s, "family": "f", "task": "parsing",
                         "column_id": cid, "cell": cell, "m": 1, "scope": "none", "seed": 1, "role": "prompt",
                         "position": pos, "held_out_count": len(held), "column_weight": w, "excluded": None})
    return rows


def test_scores_are_column_weighted_and_need_every_answer():
    rows = tier_rows()
    ans = {("m1-s1-000", 1, "m1-s1-000-h0"): "2023-02-01", ("m1-s1-000", 1, "m1-s1-000-h1"): None,
           ("m1-s1-000", 1, "m1-s1-000-h2"): None,
           ("m1-s1-001", 1, "m1-s1-001-h0"): "2023-02-04T00:00:00", ("m1-s1-001", 1, "m1-s1-001-h1"): "2023-02-04"}
    res = score_columns(rows, {"sys": ans}, boot=200)
    p = res["cells"]["m1"][1]["parsing"]
    assert p["columns"] == 2 and p["sys"]["weighted"] == approx(0.75 * 0.5 + 0.25 * 1.0)
    a = res["cells"]["m1"][1]["abstention"]
    assert a["sys"]["weighted"] == approx(0.75 * 1.0 + 0.25 * 0.0) and a["sys"]["no_answer"] == approx(0.75)
    lo, hi = p["sys"]["weighted_ci"]
    assert lo <= p["sys"]["weighted"] <= hi
    assert score_columns(rows, {"sys": ans}, boot=200) == res                       # seeded
    # a held-out string without an answer row is refused, or counted as no answer
    del ans[("m1-s1-000", 1, "m1-s1-000-h1")]
    with raises(SystemExit):
        score_columns(rows, {"sys": ans})
    assert score_columns(rows, {"sys": ans}, allow_missing=True)["cells"]["m1"][1]["parsing"]["sys"]["weighted"] \
        == approx(0.75 * 0.5 + 0.25)


def test_the_verb_writes_answers_runs_and_meta(tmp_path):
    importorskip("polars")
    from messy_datetimes.cli import main
    tier = tmp_path / "cols.jsonl.gz"
    with gzip.open(tier, "wt") as g:
        for r in tier_rows():
            g.write(json.dumps(r) + "\n")
    out = tmp_path / "answers_polars_columns.jsonl"
    assert main(["infer", "--system", "polars", "--tier", str(tier), "--k", "1,3", "--out", str(out)]) == 0
    answers = [json.loads(l) for l in open(out)]
    runs = [json.loads(l) for l in open(tmp_path / "answers_polars_columns.runs.jsonl")]
    meta = json.loads((tmp_path / "answers_polars_columns.jsonl.meta.json").read_text())
    assert [(r["column_id"], r["k"]) for r in runs] == [("m1-s1-000", 1), ("m1-s1-000", 3), ("m1-s1-001", 1)]
    assert len(answers) == 3 + 3 + 2 and meta["system"] == "polars" and meta["versions"]["polars"]
    assert all(r["held_out"] and r["parse_ms_per_value"] >= 0 and r["host"] == "local" for r in runs)
    first = {(a["k"], a["id"]): a["answer"] for a in answers}
    assert first[(3, "m1-s1-000-h0")] == "2023-02-01" and first[(3, "m1-s1-000-h2")] is None
    assert main(["score", "--tier", str(tier), "--answers", str(out)]) == 0
