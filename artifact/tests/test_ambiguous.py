"""
Tests of the order-ambiguous experiment (messy_datetimes.ambiguity, `messy-datetimes ambiguous`):

    1. at most one datetime per answer
    2. no warning or note mentions ambiguity on an ambiguous value, or the verb flags it
    3. an answer is one of the valid readings, unless listed as a known misread
    4. the twin control (no answer: format rejected vs twin answered)
    5. twin construction: same digit count when exact, exactly one valid reading
    6. the harness-error rule: a broken adapter aborts the run instead of reporting no answer

The parser tests run on the Python parsers installed here (the [parsers] extra; the image has all of them) and skip
the others.

    pytest tests/test_ambiguous.py
"""
import importlib.util
import json
from datetime import date

import pytest

from messy_datetimes import ambiguity
from messy_datetimes.ambiguity import answer_date, classify, readings, twin, twins

PAPER_NOW_MS = 1792306800000          # 2026-10-18T07:00:00Z
TZ = "Europe/Zurich"

# order-ambiguous strings of the kinds the sample holds: slashes, dots, hyphens, spaces, one-digit fields, two-digit
# years read first, a time or an offset after the date
AMBIGUOUS = ["03/04/2020", "10/06/2024", "09.10.2020", "4/10/2020 12:50 pm", "6/4/2021 9:38 AM", "2. 7. 2021",
             "05-06-2019", "03-07-24T15:41 +00:00", "24-03-26", "31/12/21", "1/2/19", "12/05/12", "04/05/11",
             "11/12/2023 14:30", "02.03.2022 08:15:00"]

# answers that are no valid reading, known per configuration: a rule over (string, the answer's date)
def literal_two_digit_year(s, got):
    """DuckDB takes a year written with one or two digits literally (04/05/11 -> 0004-05-11, 24-03-26 -> 0024-03-26,
    1/2/19 -> 0001-02-19): the answer is the string's fields in some year-month-day order, the year not widened"""
    if got is None or got.year >= 100:
        return False
    _, spans = ambiguity.locate(s)
    f = [int(s[a:b]) for a, b in spans]
    return any((f[y], f[m], f[d]) == (got.year, got.month, got.day) for y, m, d in ambiguity.FIELDS.values())


KNOWN_MISREADS = {"duckdb-try_cast": literal_two_digit_year, "duckdb-strptime": literal_two_digit_year}
# warnings or notes that speak of the order of day and month on an ambiguous string (none known): a new one fails the
# test so that it is looked at; the verb records every one (warnings.csv, results.csv mentions_ambiguity)
KNOWN_AMBIGUITY_WARNINGS = {}


def have(module):
    return importlib.util.find_spec(module) is not None


PYTHON_CONFIGS = [c for c, m in [("dateutil-null", "dateutil"), ("dateutil-fuzzy", "dateutil"),
                                 ("dateutil-best_effort", "dateutil"), ("dateparser-null", "dateparser"),
                                 ("dateparser-strict", "dateparser"), ("duckdb-try_cast", "duckdb"),
                                 ("duckdb-strptime", "duckdb"), ("pandas-null", "pandas"),
                                 ("pandas-dayfirst", "pandas"), ("polars-null", "polars"),
                                 ("sqlite-datetime", "sqlite3"), ("sqlite-auto", "sqlite3")] if have(m)]


def run_strict(config, inputs):
    from messy_datetimes.runners.parsers import run_parser
    diag = {}
    out = run_parser(config, inputs, PAPER_NOW_MS, TZ, strict=True, diagnostics=diag)
    return [a for a, _ in out], diag


# ---- readings
def test_readings_follow_the_scorer():
    from messy_datetimes import rules
    assert readings("03/04/2020") == {"day_first": date(2020, 4, 3), "month_first": date(2020, 3, 4)}
    assert readings("24-03-26") == {"day_first": date(2026, 3, 24), "year_first": date(2024, 3, 26)}
    assert readings("1/1/2021") == {"day_first": date(2021, 1, 1), "month_first": date(2021, 1, 1)}
    assert not ambiguity.is_ambiguous("1/1/2021")                    # both orders name the same day
    assert not ambiguity.is_ambiguous("2020. 10. 2.")                # 2020 is no day and no month
    assert not ambiguity.is_ambiguous("25/04/2020")
    assert readings("75-03-04")["year_first"] == date(1975, 3, 4)    # 70-99 -> 19xx, as the scorer reads it
    assert "year_first" not in readings("1/2/19")                    # a year has two or four digits, not one
    assert rules.ambiguous_order("6.6.23") and not ambiguity.is_ambiguous("6.6.23")   # the scorer's rule reads 6 as 2006
    for s in AMBIGUOUS:
        assert ambiguity.is_ambiguous(s) == (rules.ambiguous_order(s) or rules.ambiguous_triple(s)), s


# ---- 5. twin construction
@pytest.mark.parametrize("s", AMBIGUOUS)
def test_twins_have_one_reading_and_keep_the_format(s):
    tw = twins(s)
    assert set(tw) == set(readings(s))
    for name, t in tw.items():
        assert t is not None, (s, name)
        assert list(readings(t["twin"])) == [name], (s, name, t["twin"])
        assert readings(t["twin"])[name] == t["reading"]
        assert t["twin"] != s
        assert len(t["twin"].replace("0", "").strip()) > 0
        if t["exact"]:
            assert ambiguity.digit_mask(t["twin"]) == ambiguity.digit_mask(s), (s, t["twin"])
        else:
            assert t["widened"] is not None
            assert len(t["twin"]) == len(s) + 1                        # one one-digit field widened to two digits
        assert "".join(c for c in t["twin"] if not c.isdigit()) == "".join(c for c in s if not c.isdigit())


def test_bc_answer_has_no_date():
    assert ambiguity.answer_date("0002-11-30 (BC) 00:00:00", "-1-11-30T00:00") == (None, 1)


def test_twin_examples():
    assert twin("03/04/2020", "day_first")["twin"] == "25/04/2020"
    assert twin("03/04/2020", "month_first")["twin"] == "03/25/2020"
    t = twin("1/2/2019", "day_first")
    assert (t["twin"], t["exact"]) == ("25/2/2019", False)              # 1 cannot exceed 12 in one digit
    t = twin("03-07-24", "day_first")                                   # 25-07-24 would also be 2025-07-24
    assert list(readings(t["twin"])) == ["day_first"] and t["exact"]


# ---- 4. the twin control and the classes
def test_classify():
    rd = readings("03/04/2020")
    assert classify(rd, date(2020, 4, 3), True, [True, True]) == ("silent_day_first", ["day_first"])
    assert classify(rd, date(2020, 3, 4), True, [True, True]) == ("silent_month_first", ["month_first"])
    assert classify(rd, date(2020, 3, 5), True, [True, True]) == ("misread", [])
    assert classify(rd, None, True, [True, True]) == ("misread", [])     # an answer that holds no date
    assert classify(rd, None, False, [False, False])[0] == "no_answer_format_rejected"
    assert classify(rd, None, False, [False, True])[0] == "no_answer_twin_answered"
    assert classify(rd, None, False, [])[0] == "no_answer_no_twin"
    rd = readings("12/05/12")                                           # day first and year first name the same day
    assert classify(rd, date(2012, 5, 12), True, [True] * 3) == ("silent_day_first", ["day_first", "year_first"])


def test_answer_date_in_the_parsers_frame():
    # never converted to UTC first: a local-time answer keeps its own date
    assert answer_date("2020-04-03T00:00:00", "03/04/2020", TZ)[0] == date(2020, 4, 3)
    assert answer_date("2020-04-03T00:00:00+00:00", "03/04/2020")[0] == date(2020, 4, 3)
    # an input with an offset: the answer is brought to that offset (as the comparator compares instants)
    assert answer_date("2024-07-04T01:41:00", "03-07-24T23:41 +00:00", TZ)[0] == date(2024, 7, 3)
    assert answer_date("2020-04-02T21:00:00+00:00", "03/04/2020 02:00 +05:00")[0] == date(2020, 4, 3)
    assert answer_date(None, "03/04/2020") == (None, 0)
    assert answer_date("2020-04-03 or 2020-03-04", "03/04/2020")[1] == 2


# ---- 1, 2, 3 on the parsers installed here
@pytest.mark.parametrize("config", PYTHON_CONFIGS)
def test_parsers_on_ambiguous_strings(config):
    inputs = AMBIGUOUS + [t["twin"] for s in AMBIGUOUS for t in twins(s).values()]
    answers, diag = run_strict(config, inputs)
    for s, a, w, n in zip(inputs, answers, diag["warnings"], diag["notes"]):
        got, n_iso = answer_date(a, s)
        assert n_iso <= 1, (config, s, a)                              # 1. at most one datetime per answer
        if s in AMBIGUOUS:
            for m in w + n:                                            # 2. none, or a known one
                if ambiguity.mentions_ambiguity(m):
                    assert (config, s) in KNOWN_AMBIGUITY_WARNINGS, f"{config} warns on the ambiguous {s!r}: {m}"
            if a is not None:                                          # 3. a valid reading, or a known misread
                ok = got in set(readings(s).values())
                assert ok or KNOWN_MISREADS.get(config, lambda *_: False)(s, got), (config, s, a)


@pytest.mark.skipif(not have("pandas"), reason="pandas not installed")
def test_pandas_warning_is_recorded_and_flagged():
    answers, diag = run_strict("pandas-null", ["13/04/2020", "03/04/2020"])
    assert answers[0].startswith("2020-04-13")
    flagged = [any(ambiguity.mentions_ambiguity(m) for m in w) for w in diag["warnings"]]
    # pandas 3.1.1 warns on the day-first twin (%d/%m/%Y inferred while dayfirst=False), and the verb flags it; on the
    # ambiguous string itself it reads month first and says nothing
    assert flagged == [True, False], diag["warnings"]
    assert answers[1].startswith("2020-03-04")


# ---- 6. the harness-error rule
def test_broken_python_adapter_aborts(monkeypatch):
    from messy_datetimes.runners import parsers, python_parsers

    def broken(config, now=None, strict=False):
        def f(s):
            raise AttributeError("module 'duckdb' has no attribute 'connect'")     # an API change, not a rejection
        return f
    monkeypatch.setattr(python_parsers, "make", broken)
    with pytest.raises(parsers.HarnessError):
        parsers.run_parser("dateutil-null", ["03/04/2020"], PAPER_NOW_MS, TZ, strict=True)


def test_documented_rejection_is_no_answer():
    answers, _ = run_strict("dateutil-null", ["no date at all", "03/04/2020"])
    assert answers[0] is None and answers[1] is not None


@pytest.mark.skipif(not have("duckdb"), reason="duckdb not installed")
def test_duckdb_client_error_aborts(monkeypatch):
    """the case of the brief: a DuckDB client-API error counted as no answer for every value"""
    import duckdb
    from messy_datetimes.runners import parsers

    class Broken:
        def execute(self, *a, **k):
            if a and str(a[0]).startswith("SET"):
                return self
            raise duckdb.InvalidInputException("client API: wrong number of parameters")
    monkeypatch.setattr(duckdb, "connect", lambda *a, **k: Broken())
    with pytest.raises(parsers.HarnessError):
        parsers.run_parser("duckdb-try_cast", ["03/04/2020"], PAPER_NOW_MS, TZ, strict=True)
    # the paper's call (strict=False) is unchanged: the same error is no answer there
    assert parsers.run_parser("duckdb-try_cast", ["03/04/2020"], PAPER_NOW_MS, TZ)[0][0] is None


def test_verb_stops_on_a_harness_error(tmp_path, monkeypatch):
    """end to end: a broken adapter stops `ambiguous`, and nothing of it is written"""
    from messy_datetimes.cli import main
    from messy_datetimes.runners import python_parsers
    sample_dir = tiny_sample(tmp_path)

    def broken(config, now=None, strict=False):
        def f(s):
            raise ImportError("No module named 'dateutil.parser'")
        return f
    monkeypatch.setattr(python_parsers, "make", broken)
    rc = main(["ambiguous", "--out", str(sample_dir), "--systems", "dateutil-null", "--boot", "20", "--frames",
               "scorer_order_ambiguous", "--tier", str(tmp_path / "tier.jsonl")])
    assert rc == 3
    assert not (sample_dir / "answers" / "dateutil-null.jsonl").exists()


def tiny_sample(tmp_path):
    rows = [{"id": f"b{i}", "value": s, "input": s, "records": 10 * (i + 1), "excluded": "order_ambiguous"}
            for i, s in enumerate(["03/04/2020", "31/12/21", "2. 7. 2021", "1/2/19"])]
    rows.append({"id": "bx", "value": "25/04/2020", "input": "25/04/2020", "records": 1000, "excluded": None})
    (tmp_path / "tier.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return tmp_path / "amb"


def test_verb_end_to_end(tmp_path):
    from messy_datetimes.cli import main
    out = tiny_sample(tmp_path)
    rc = main(["ambiguous", "--out", str(out), "--systems", "dateutil-null,dateutil-best_effort", "--boot", "20",
               "--records", "200", "--frames", "scorer_order_ambiguous", "--tier", str(tmp_path / "tier.jsonl"),
               "--allow-version-mismatch"])
    assert rc == 0
    meta = json.loads((out / "sample.json").read_text())
    assert meta["sample"]["seed"] and meta["sample"]["records"] == 200 and meta["kept_draws"] == 200
    sample = [json.loads(l) for l in open(out / "sample.jsonl")]
    assert {e["input"] for e in sample} <= {"03/04/2020", "31/12/21", "2. 7. 2021", "1/2/19"}
    import csv
    rows = list(csv.DictReader(open(out / "results.csv")))
    assert {r["system"] for r in rows} == {"dateutil-null", "dateutil-best_effort"}
    assert all(r["class"] in ambiguity.CLASSES for r in rows)
    summary = json.loads((out / "summary.json").read_text())
    assert set(summary["rows"]) == {"dateutil-null"}                  # the sweep shares dateutil's row
    total = sum(v[0] for v in summary["rows"]["dateutil-null"]["all"].values())
    assert abs(total - 100) < 1e-9
    assert "tab:ambiguous_draft" in (out / "table.tex").read_text()
    # resume: a second call runs nothing and gives the same report
    before = (out / "results.csv").read_text()
    assert main(["ambiguous", "--out", str(out), "--systems", "dateutil-null", "--boot", "20", "--records", "200",
                 "--frames", "scorer_order_ambiguous", "--tier", str(tmp_path / "tier.jsonl")]) == 0
    assert (out / "results.csv").read_text() == before


# ---- 6. language models (--model, brief of 2026-11-20, C1)
def test_classify_model_answer():
    from messy_datetimes.ambiguity import classify_model_answer
    rd = readings("03/04/2020")
    assert classify_model_answer(rd, "2020-04-03", "03/04/2020") == ("silent_day_first", ["day_first"], False)
    assert classify_model_answer(rd, "2020-03-04", "03/04/2020") == ("silent_month_first", ["month_first"], False)
    assert classify_model_answer(rd, "2020-05-04", "03/04/2020")[0] == "misread"
    assert classify_model_answer(rd, "AMBIGUOUS", "03/04/2020") == ("ambiguous", [], False)
    assert classify_model_answer(rd, "Ambiguous", "03/04/2020")[0] == "ambiguous"
    assert classify_model_answer(rd, "NONE", "03/04/2020") == ("none", [], False)
    assert classify_model_answer(rd, "I cannot tell", "03/04/2020")[0] == "misread"
    # a reply that gives a date is a date loaded, even when it also says ambiguous (counted as hedged)
    assert classify_model_answer(rd, "2020-03-04", "03/04/2020", "ambiguous; assuming M-D-Y: 2020-03-04") == \
        ("silent_month_first", ["month_first"], True)
    # a twin: its one reading
    assert classify_model_answer({"day_first": date(2020, 4, 25)}, "2020-04-25", "25/04/2020")[0] == "silent_day_first"


def test_the_ambiguity_prompt_is_the_conventions_prompt_plus_one_sentence():
    from messy_datetimes.registry import load
    p = load("prompts")["prompts"]
    assert p["direct1_conv_ambiguous"]["template"] == (p["direct1_conv"]["template"] + " If the string does not settle "
                                                       "which number is the day, which the month and which the year, "
                                                       "answer AMBIGUOUS.")
    assert p["direct1_conv_ambiguous"]["system"] == p["direct1_conv"]["system"]
    assert p["direct1_conv_ambiguous"]["group"] == "ambiguous"


def test_verb_with_a_model(tmp_path, monkeypatch):
    """end to end against a mocked OpenAI-compatible endpoint: the model's rows, the twin control, no parser run"""
    import csv
    import httpx
    from messy_datetimes.cli import main
    from messy_datetimes.runners import llm
    out = tiny_sample(tmp_path)
    seen = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"object": "list", "data": [{"id": "m"}]})
        body = json.loads(request.content)
        user = body["messages"][1]["content"]
        seen.append(user)
        value = user.split('"')[1]
        rd = readings(value)
        if len(set(rd.values())) >= 2:
            text = "AMBIGUOUS" if value.startswith("03/04") else min(rd.values()).isoformat()
        else:
            text = next(iter(rd.values())).isoformat() if rd else "NONE"
        return httpx.Response(200, json={"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 120, "completion_tokens": 6}})
    orig = llm.run
    monkeypatch.setattr(llm, "run", lambda a, rows, path, transport=None: orig(a, rows, path,
                                                                                transport=httpx.MockTransport(handler)))
    rc = main(["ambiguous", "--out", str(out), "--model", "vllm:m", "--base-url", "http://127.0.0.1:8000/v1",
               "--boot", "20", "--records", "200", "--frames", "scorer_order_ambiguous",
               "--tier", str(tmp_path / "tier.jsonl")])
    assert rc == 0
    assert not (out / "answers" / "dateutil-null.jsonl").exists()          # only --model: no parser runs
    assert seen and all(u.endswith("answer AMBIGUOUS.") for u in seen)
    summary = json.loads((out / "llm_summary.json").read_text())
    (key, row), = summary["rows"].items()
    assert key == "vllm_m__direct1_conv_ambiguous"
    assert abs(sum(v[0] for v in row["all"].values()) - 100) < 1e-9
    assert row["twins"]["right"][0] == 100.0 and row["twins"]["ambiguous"][0] == 0.0
    rows = list(csv.DictReader(open(out / "llm_results.csv")))
    by = {r["input"]: r["class"] for r in rows}
    if "03/04/2020" in by:
        assert by["03/04/2020"] == "ambiguous"
    meta = json.loads((out / "answers" / "llm" / f"{key}.meta.json").read_text())
    assert meta["tokens_in"] == 120 * meta["inputs"] and meta["prompt"] == "direct1_conv_ambiguous"
    assert "AMBIGUOUS" in (out / "llm_table.tex").read_text()
