"""
Tests of the parser registry (registry/parsers.json) behind `messy-datetimes parsers` and `run`: the 27 configurations
of the paper's scorer, the defaults of the library names, and the 25-format list, the same in the registry, the
Python runner and the Java server.

    pytest tests/test_parsers_registry.py
"""
import re
from importlib import resources

from pytest import mark, raises

from messy_datetimes.registry import load
from messy_datetimes.runners import parsers as runners, python_parsers
from messy_datetimes.verbs.parsers import resolve

# score_families.py PARSERS: the configurations the paper scores
PAPER = ["dateparser-null", "dateparser-strict", "dateutil-null", "dateutil-fuzzy", "dateutil-best_effort",
         "dateutil-best_effort_fuzzy", "chrononode-null", "jsdate-null", "fuzzydate-null", "dataprep-null", "natty-null",
         "sutime-nodct", "sutime-dct", "heideltime-nodct", "javatime-iso", "javatime-formats", "duckdb-try_cast",
         "duckdb-strptime", "postgres-mdy", "postgres-dmy", "pandas-null", "pandas-dayfirst", "polars-null",
         "mysql-cast", "mysql-strict", "sqlite-datetime", "sqlite-auto"]
R = load("parsers")


def test_the_configurations():
    assert [c["name"] for c in R["configurations"]] == PAPER
    assert set(runners.ALL) == set(PAPER)
    for c in R["configurations"]:
        assert runners.runtime_of(c["name"]) == c["runtime"]


def test_local_time_parsers():
    # the scorer re-attaches the run's zone to these three (score_families.py LOCAL)
    assert {c["name"] for c in R["configurations"] if c["answers_in_local_time"]} == {"chrononode-null", "jsdate-null", "natty-null"}


@mark.parametrize("name, config", [("dateparser", "dateparser-null"), ("DuckDB", "duckdb-try_cast"),
                                   ("sutime", "sutime-nodct"), ("dateparser-strict", "dateparser-strict"),
                                   ("chrono-node", "chrononode-null"), ("java.time", "javatime-iso"),
                                   ("PostgreSQL", "postgres-mdy"), ("pandas", "pandas-null"), ("polars", "polars-null"),
                                   ("MySQL", "mysql-cast"), ("SQLite", "sqlite-datetime")])
def test_library_names_resolve_to_their_default(name, config):
    assert resolve(name)["name"] == config


def test_unknown_name():
    with raises(SystemExit):
        resolve("no-such-parser")


def test_the_25_formats_are_one_list():
    by = {c["name"]: c for c in R["configurations"]}
    assert by["duckdb-strptime"]["options"]["formats"] == python_parsers.STRPTIME_FORMATS
    java = resources.files("messy_datetimes.runners").joinpath("JavaTimeServer.java").read_text()
    body = java[java.index("PATTERNS = {"):java.index("};", java.index("PATTERNS = {"))]
    patterns = re.findall(r'"((?:[^"\\]|\\.)*)"', body)
    assert len(patterns) == 25
    assert by["javatime-formats"]["options"]["formats"] == [p.replace("\\'", "'") for p in patterns]


def test_step2_python_systems():
    # pandas and Polars one value at a time (PostgreSQL needs a server: tests/test_run_parsers.py covers the others)
    importorskip = __import__("pytest").importorskip
    importorskip("pandas"), importorskip("polars")
    assert python_parsers.make("pandas-null")("2024-03-05 10:00") == "2024-03-05T10:00:00"
    assert python_parsers.make("pandas-dayfirst")("03/04/2024") == "2024-04-03T00:00:00"
    assert python_parsers.make("pandas-null")("no date here") is None
    assert python_parsers.make("polars-null")("2024-03-05") == "2024-03-05T00:00:00"
    assert python_parsers.make("polars-null")("March 5, 2024") is None


def test_sqlite_one_value_at_a_time():
    # the engine is the interpreter's own (MySQL needs a server: the image's smoke test covers it)
    f, g = python_parsers.make("sqlite-datetime"), python_parsers.make("sqlite-auto")
    assert f("2024-01-05 10:00") == "2024-01-05T10:00:00"
    assert f("2024-01-05T10:00:00+02:00") == "2024-01-05T08:00:00+00:00"       # an offset is read: the answer is UTC
    assert f("12:34") == "2000-01-01T12:34:00"                                  # a time alone gets a date
    assert f("Jan 5, 2024") is None and f("2024-1-5") is None
    assert f("1700000000") is None and g("1700000000") == "2023-11-14T22:13:20"   # 'auto' reads a Unix time
