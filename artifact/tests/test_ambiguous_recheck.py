"""
test_ambiguous_recheck.py (2026-11-19, claude): an independent recomputation of a stratified sample of the `ambiguous`
verb's results (recheck_ambiguous/cases.jsonl, built by recheck_ambiguous/build_cases.py: every class each of the 27
configurations was given, up to 3 strings per class, 10 strings per configuration at least).

Independent of the code under test: nothing here imports messy_datetimes. Each configuration is called directly as the
registry (registry/parsers.json, "call") documents it, not through runners/; PostgreSQL and MySQL run on throwaway
servers this module starts; the Node and JVM configurations through recheck_node.js, RecheckJvm.java and
RecheckHeidel.java. The readings of a string are derived afresh (`readings` below), not by ambiguity.py. For every case
the test asserts:

    the recorded readings are the string's readings, and each twin has exactly the one reading it was built for
    (this check found the one-digit year that ambiguity.py read as a year, 2.7.11 -> 2002-07-11, fixed 2026-11-19)
    the configuration answers (or not) as recorded, and the answer's calendar date is the recorded one
    the class follows from the answer: silent D-M-Y / M-D-Y / Y-M-D, misread, or no answer (twin answered or not)

Needs every runtime of the paper's parser runs (the variables the Docker image sets: MESSY_DATETIMES_PG_BIN,
MESSY_DATETIMES_MYSQL_BIN, MESSY_DATETIMES_NODE, NODE_PATH, MESSY_DATETIMES_JAVA, MESSY_DATETIMES_JVM_CLASSPATH,
MESSY_DATETIMES_HEIDELTIME_CLASSPATH, MESSY_DATETIMES_HEIDELTIME_CONFIG, MESSY_DATETIMES_DATAPREP_PYTHON); off unless
MESSY_DATETIMES_RECHECK=1, and then a missing runtime fails rather than skips.

    MESSY_DATETIMES_RECHECK=1 pytest tests/test_ambiguous_recheck.py
"""
import base64
import json
import os
import re
import shutil
import sqlite3  # noqa: F401  first: its ICU needs the s4 environment's libstdc++ before duckdb/polars load the system one
import subprocess
import tempfile
import time
import warnings
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

HERE = Path(__file__).parent / "recheck_ambiguous"
REGISTRY = json.loads((Path(__file__).parents[1] / "src" / "messy_datetimes" / "registry" / "parsers.json").read_text())
CONFIGS = {c["name"]: c for c in REGISTRY["configurations"]}
# MESSY_DATETIMES_RECHECK_CASES: another case file (build_cases.py --all: every row of a run)
CASES = [json.loads(line) for line in open(os.environ.get("MESSY_DATETIMES_RECHECK_CASES") or HERE / "cases.jsonl",
                                           encoding="utf-8")]
ON = os.environ.get("MESSY_DATETIMES_RECHECK") == "1"
pytestmark = pytest.mark.skipif(not ON, reason="MESSY_DATETIMES_RECHECK=1 runs the recheck (needs every parser runtime)")

ZONE = ZoneInfo("Europe/Zurich")                     # the run's zone (answers/*.meta.json: timezone, local_zone)
NOW = datetime(2026, 10, 18, 9, 0, tzinfo=ZONE)      # the run's reference time (meta: reference_time)
LOCAL_TIME = {n for n, c in CONFIGS.items() if c.get("answers_in_local_time")}
NONDATE = "no calendar date"                         # an answer that names no date of the proleptic calendar (BC, 0025-02-29)


# ---- the readings of a string, derived afresh
TRIPLE = re.compile(r"(?<!\d)(\d{1,4})(?:[./\-]\s?|\s)(\d{1,2})(?:[./\-]\s?|\s)(\d{1,4})(?![\d:])")


def full_year(text: str):
    """a year field: four digits as written, two digits by the scorer's convention (00-69 -> 20xx, 70-99 -> 19xx)"""
    v = int(text)
    return v if len(text) == 4 else (2000 + v if v < 70 else 1900 + v) if len(text) == 2 else None


def readings(s: str) -> dict:
    """{reading: date} of the first three numbers of s joined by separators (. / - with an optional space, or a space):
    a year of 2 or 4 digits, a day and a month of 1 or 2"""
    m = TRIPLE.search(s)
    if not m:
        return {}
    a, b, c = m.group(1), m.group(2), m.group(3)
    out = {}
    for name, (y, mo, d) in {"day_first": (c, b, a), "month_first": (c, a, b), "year_first": (a, b, c)}.items():
        if len(mo) > 2 or len(d) > 2 or full_year(y) is None:
            continue
        try:
            out[name] = date(full_year(y), int(mo), int(d))
        except ValueError:
            pass
    return out


# ---- the date of an answer, in the parser's frame
INPUT_OFFSET = re.compile(r"\d:\d\d(?::\d\d)?(?:[.,]\d+)?\s*(Z|[+-]\d\d(?::?\d\d)?)\s*$", re.I)
ANSWER = re.compile(r"^(-?\d{3,})-(\d\d)-(\d\d)(\s*\(BC\))?(?:[T ](\d\d):(\d\d)(?::(\d\d))?(?:\.\d+)?)?"
                    r"\s*(Z|[+-]\d\d(?::?\d\d)?)?(\s*\(?BC\)?)?$")       # DuckDB: 0002-11-30 (BC) 00:00:00


def offset(text: str) -> timedelta:
    if text.upper() == "Z":
        return timedelta(0)
    sign = -1 if text[0] == "-" else 1
    digits = text[1:].replace(":", "")
    return sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:4] or 0))


def from_text(text: str):
    """an engine's text answer -> datetime (aware when it carries an offset), NONDATE for a year before 1 or BC"""
    m = ANSWER.match(text.strip())
    assert m, f"unreadable answer {text!r}"
    y, mo, d, bc1, hh, mm, ss, off, bc = m.groups()
    if bc1 or bc or int(y) < 1:
        return NONDATE
    try:
        dt = datetime(int(y), int(mo), int(d), int(hh or 0), int(mm or 0), int(ss or 0))
    except ValueError:                     # HeidelTime's TIMEX3 0025-02-29: no day of the calendar
        return NONDATE
    return dt.replace(tzinfo=timezone(offset(off))) if off else dt


def answer_date(config: str, answer, value: str):
    """the calendar date of an answer as written; brought to the value's own UTC offset first when it has one"""
    if answer is None or answer == NONDATE:
        return answer
    m = INPUT_OFFSET.search(value)
    if m:
        if answer.tzinfo is None and config in LOCAL_TIME:
            answer = answer.replace(tzinfo=ZONE)
        if answer.tzinfo is not None:
            answer = answer.astimezone(timezone(offset(m.group(1))))
    return answer.date()


# ---- the configurations, called directly
def call_python(config: str, values: list) -> list:
    out = []
    if config.startswith("dateutil"):
        from dateutil.parser import parse
        fuzzy = CONFIGS[config]["options"]["fuzzy"]
        sweep = [(False, False), (False, True), (True, False), (True, True)] if "best_effort" in config else [(False, False)]
        for s in values:
            got = None
            for d, y in sweep:
                try:
                    got = parse(s, dayfirst=d, yearfirst=y, fuzzy=fuzzy, default=datetime(2026, 10, 18))
                    break
                except (ValueError, OverflowError):
                    pass
            out.append(got)
    elif config.startswith("dateparser"):
        import dateparser
        settings = {"RELATIVE_BASE": NOW.replace(tzinfo=None)}
        if config == "dateparser-strict":
            settings["STRICT_PARSING"] = True
        out = [dateparser.parse(s, settings=dict(settings)) for s in values]
    elif config == "fuzzydate-null":
        import fuzzydate
        for s in values:
            try:
                out.append(fuzzydate.to_datetime(s, now=NOW.astimezone(timezone.utc)))
            except ValueError:
                out.append(None)
            except BaseException as e:            # the Rust core's panic (pyo3 PanicException), recorded as no answer
                if type(e).__name__ != "PanicException":
                    raise
                out.append(None)
    elif config.startswith("pandas"):
        import pandas as pd
        for s in values:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                v = pd.to_datetime(s, dayfirst=config == "pandas-dayfirst", errors="coerce")
            out.append(None if pd.isna(v) else from_text(v.isoformat()))     # pandas 3 holds years before 1
    elif config == "polars-null":
        import polars as pl
        for s in values:
            try:
                out.append(pl.Series([s]).str.to_datetime(strict=False)[0])
            except (pl.exceptions.ComputeError, pl.exceptions.InvalidOperationError):
                out.append(None)
    elif config.startswith("duckdb"):
        import duckdb
        con = duckdb.connect(config={"threads": 1})
        fmts = CONFIGS["duckdb-strptime"]["options"]["formats"]
        for s in values:
            if config == "duckdb-try_cast":
                v = con.execute("SELECT CAST(TRY_CAST(? AS TIMESTAMP) AS VARCHAR)", [s]).fetchone()[0]
            else:
                v = con.execute("SELECT CAST(try_strptime(?, ?) AS VARCHAR)", [s, fmts]).fetchone()[0]
            out.append(None if v is None else from_text(v))
    elif config.startswith("sqlite"):
        import sqlite3
        con = sqlite3.connect(":memory:")
        q = "SELECT datetime(?)" if config == "sqlite-datetime" else "SELECT datetime(?, 'auto')"
        for s in values:
            v = con.execute(q, (s,)).fetchone()[0]
            out.append(None if v is None else from_text(v))
    else:
        raise KeyError(config)
    return out


def b64_lines(config: str, values: list) -> str:
    return "".join(f"{config}\t{base64.b64encode(s.encode()).decode()}\n" for s in values)


def text_answers(lines: list, n: int) -> list:
    assert len(lines) == n, (len(lines), n)
    bad = [x for x in lines if x.startswith("EXC:")]
    assert not bad, f"the library raised: {bad[:3]}"
    return [from_text(x) if x else None for x in lines]


def call_node(config: str, values: list) -> list:
    env = {**os.environ, "TZ": "Europe/Zurich", "RECHECK_NOW": NOW.isoformat()}
    r = subprocess.run([os.environ["MESSY_DATETIMES_NODE"], str(HERE / "recheck_node.js")], input=b64_lines(config, values),
                       capture_output=True, text=True, env=env, check=True)
    return text_answers(r.stdout.split("\n")[:-1], len(values))


@pytest.fixture(scope="session")
def jvm_classes():
    java = Path(os.environ["MESSY_DATETIMES_JAVA"])
    d = Path(tempfile.mkdtemp(prefix="recheck_jvm_"))
    for src, cp in (("RecheckJvm.java", os.environ["MESSY_DATETIMES_JVM_CLASSPATH"]),
                    ("RecheckHeidel.java", os.environ["MESSY_DATETIMES_HEIDELTIME_CLASSPATH"])):
        subprocess.run([str(java.parent / "javac"), "-nowarn", "-cp", cp, "-d", str(d), str(HERE / src)], check=True,
                       capture_output=True)
    yield d
    shutil.rmtree(d, ignore_errors=True)


def call_jvm(config: str, values: list, classes: Path) -> list:
    with tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False, encoding="utf-8") as f:
        f.write(b64_lines(config, values))
    java = os.environ["MESSY_DATETIMES_JAVA"]
    if config == "heideltime-nodct":
        cmd = [java, "-Duser.timezone=Europe/Zurich", "-cp", f"{classes}:{os.environ['MESSY_DATETIMES_HEIDELTIME_CLASSPATH']}",
               "RecheckHeidel", "heideltime", f.name, os.environ["MESSY_DATETIMES_HEIDELTIME_CONFIG"]]
    else:
        cmd = [java, "-Xmx8g", "-Duser.timezone=Europe/Zurich", "-cp", f"{classes}:{os.environ['MESSY_DATETIMES_JVM_CLASSPATH']}",
               "RecheckJvm", "main", f.name]
    r = subprocess.run(cmd, capture_output=True, text=True, check=True)
    os.unlink(f.name)
    return text_answers(r.stdout.split("\n")[:-1], len(values))


DATAPREP = r"""
import base64, json, sys
import pandas as pd
from dataprep.clean import clean_date
for line in sys.stdin:
    s = base64.b64decode(line.split("\t", 1)[1]).decode()
    v = clean_date(pd.DataFrame({"x": [s]}), "x", output_format="YYYY-MM-DD hh:mm:ss", report=False)["x_clean"][0]
    print(json.dumps(None if pd.isna(v) else str(v)))
"""


def call_dataprep(values: list) -> list:
    r = subprocess.run([os.environ["MESSY_DATETIMES_DATAPREP_PYTHON"], "-c", DATAPREP],
                       input=b64_lines("dataprep-null", values), capture_output=True, text=True, check=True)
    lines = [json.loads(x) for x in r.stdout.strip().split("\n")]
    assert len(lines) == len(values)
    return [None if x is None else from_text(x.replace(" ", "T", 1)) for x in lines]


@pytest.fixture(scope="session")
def pg():
    bin_ = os.environ["MESSY_DATETIMES_PG_BIN"]
    d = tempfile.mkdtemp(prefix="recheck_pg_")
    subprocess.run([f"{bin_}/initdb", "-D", f"{d}/data", "-A", "trust", "-E", "UTF8", "--locale=C", "-U", "postgres"],
                   check=True, capture_output=True)
    subprocess.run([f"{bin_}/pg_ctl", "-D", f"{d}/data", "-w", "-l", f"{d}/log", "-o",
                    f"-c listen_addresses='' -c unix_socket_directories='{d}'", "start"], check=True, capture_output=True)
    yield d
    subprocess.run([f"{bin_}/pg_ctl", "-D", f"{d}/data", "-m", "immediate", "stop"], capture_output=True)
    shutil.rmtree(d, ignore_errors=True)


def call_pg(config: str, values: list, sock: str) -> tuple:
    import psycopg
    with psycopg.connect(host=sock, user="postgres", dbname="postgres", autocommit=True) as con:
        version = con.execute("SHOW server_version").fetchone()[0]
        con.execute("SET datestyle TO " + ("'ISO, MDY'" if config == "postgres-mdy" else "'ISO, DMY'"))
        con.execute("SET timezone TO 'UTC'")
        out = []
        for s in values:
            try:
                out.append(from_text(con.execute("SELECT (%s::text)::timestamptz::text", (s,)).fetchone()[0]))
            except psycopg.errors.DataError:
                out.append(None)
    return out, version


@pytest.fixture(scope="session")
def mysql():
    bin_ = Path(os.environ["MESSY_DATETIMES_MYSQL_BIN"])
    d = tempfile.mkdtemp(prefix="recheck_my_")
    base = [str(bin_ / "mysqld"), "--no-defaults", f"--basedir={bin_.parent}", f"--datadir={d}/data"]
    subprocess.run(base + ["--initialize-insecure"], check=True, capture_output=True)
    p = subprocess.Popen(base + [f"--socket={d}/sock", "--skip-networking", "--mysqlx=OFF", f"--pid-file={d}/pid",
                                 f"--log-error={d}/err"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    import mysql.connector
    for _ in range(120):
        try:
            mysql.connector.connect(unix_socket=f"{d}/sock", user="root").close()
            break
        except mysql.connector.Error:
            time.sleep(0.5)
    yield f"{d}/sock"
    p.terminate()
    p.wait(60)
    shutil.rmtree(d, ignore_errors=True)


def call_mysql(config: str, values: list, sock: str) -> tuple:
    import mysql.connector
    cons = []
    for zone in ("+00:00", "+05:00"):        # cast in two sessions: the answers differ only where MySQL read an offset
        con = mysql.connector.connect(unix_socket=sock, user="root")
        cur = con.cursor()
        cur.execute(f"SET time_zone = '{zone}'")
        cons.append((con, cur))
    cons[0][1].execute("SELECT VERSION()")
    version = cons[0][1].fetchone()[0]
    out = []
    for s in values:
        got, codes = [], set()
        for con, cur in cons:
            try:
                cur.execute("SELECT CAST(%s AS DATETIME(6))", (s,))
                v = cur.fetchone()[0]
                cur.execute("SHOW WARNINGS")
                codes |= {w[1] for w in cur.fetchall()}
            except mysql.connector.errors.DataError:
                v = None
            got.append(v)
        v = got[0]
        if v is None or (config == "mysql-strict" and 1292 in codes):
            out.append(None)
        elif v.year < 1:
            out.append(NONDATE)
        else:
            out.append(v.replace(microsecond=0, tzinfo=timezone.utc) if got[0] != got[1] else v.replace(microsecond=0))
    for con, _ in cons:
        con.close()
    return out, version


# ---- every answer the test needs, computed once
@pytest.fixture(scope="session")
def direct(jvm_classes, pg, mysql):
    """{config: {value: answer}} over the cases' strings and twins and the hand-written cases; {config: server version}"""
    need = defaultdict(set)
    for c in CASES:
        need[c["system"]] |= {c["input"], *c["twins"].values()}
    for config, s, _ in GOLDEN:
        need[config].add(s)
    answers, versions = {}, {}
    for config, vals in sorted(need.items()):
        vals = sorted(vals)
        rt = CONFIGS[config]["runtime"]
        if config.startswith("postgres"):
            got, versions[config] = call_pg(config, vals, pg)
        elif config.startswith("mysql"):
            got, versions[config] = call_mysql(config, vals, mysql)
        elif rt == "python":
            got = call_python(config, vals)
        elif rt == "python3.10":
            got = call_dataprep(vals)
        elif rt == "node":
            got = call_node(config, vals)
        elif rt == "jvm":
            got = call_jvm(config, vals, jvm_classes)
        else:
            raise KeyError(rt)
        answers[config] = dict(zip(vals, got))
    return answers, versions


def classify(config: str, case: dict, answers: dict):
    """(class, the answer's date) of a case, from the direct answers alone"""
    a = answers[config]
    rd = readings(case["input"])
    got = answer_date(config, a[case["input"]], case["input"])
    if a[case["input"]] is None:
        twin_answered = [a[t] is not None for t in case["twins"].values()]
        return ("no_answer_twin_answered" if any(twin_answered) else "no_answer_format_rejected"), None
    hits = [r for r in ("day_first", "month_first", "year_first") if r in rd and rd[r] == got]
    return (f"silent_{hits[0]}" if hits else "misread"), got


# ---- hand-written cases: documented behaviour, independent of the run
GOLDEN = [
    ("dateutil-null", "03/04/2020", date(2020, 3, 4)),         # dayfirst=False by default: month first
    ("dateutil-fuzzy", "03/04/2020", date(2020, 3, 4)),
    ("dateutil-best_effort", "03/04/2020", date(2020, 3, 4)),  # the sweep's first setting (F, F) already answers
    ("dateutil-null", "25/04/2020", date(2020, 4, 25)),        # a first field above 12 can only be the day
    ("pandas-null", "03/04/2020", date(2020, 3, 4)),
    ("pandas-dayfirst", "03/04/2020", date(2020, 4, 3)),
    ("postgres-mdy", "03/04/2020", date(2020, 3, 4)),          # DateStyle MDY
    ("postgres-dmy", "03/04/2020", date(2020, 4, 3)),          # DateStyle DMY
    ("jsdate-null", "03/04/2020", date(2020, 3, 4)),           # V8 reads n/n/yyyy month first
    ("javatime-iso", "03/04/2020", None),                      # ISO 8601 only
    ("javatime-formats", "03/04/2020", None),                  # its 25 patterns hold no all-numeric d/m/y
    ("duckdb-strptime", "03/04/2020", None),                   # the same 25 patterns
    ("duckdb-try_cast", "03/04/2020", None),                   # a TIMESTAMP cast reads ISO 8601 only
    ("sqlite-datetime", "03/04/2020", None),                   # datetime() reads ISO 8601 only
    ("sqlite-auto", "03/04/2020", None),
    ("dateutil-null", "2020-03-04", date(2020, 3, 4)),         # an unambiguous control
    ("duckdb-try_cast", "2020-03-04", date(2020, 3, 4)),
    ("sqlite-datetime", "2020-03-04", date(2020, 3, 4)),
    ("javatime-iso", "2020-03-04", date(2020, 3, 4)),
]


def test_versions(direct):
    """the libraries are the registry's versions (Table 6)"""
    import importlib.metadata as md
    import sqlite3
    _, versions = direct
    assert md.version("python-dateutil") == CONFIGS["dateutil-null"]["version"]
    for pkg, cfg in (("dateparser", "dateparser-null"), ("pandas", "pandas-null"), ("polars", "polars-null"),
                     ("duckdb", "duckdb-try_cast")):
        assert md.version(pkg) == CONFIGS[cfg]["version"], pkg
    assert md.version("fuzzy-date") == CONFIGS["fuzzydate-null"]["version"]
    assert sqlite3.sqlite_version == CONFIGS["sqlite-datetime"]["version"]
    assert versions["postgres-mdy"].split()[0] == CONFIGS["postgres-mdy"]["version"]
    assert versions["mysql-cast"].split("-")[0] == CONFIGS["mysql-cast"]["version"]
    node = subprocess.run([os.environ["MESSY_DATETIMES_NODE"], "-p",
                           "process.version + ' ' + require('chrono-node/package.json').version"],
                          capture_output=True, text=True, env={**os.environ}).stdout.split()
    if len(node) < 2:                    # the package's "exports" hides package.json: read it from NODE_PATH
        node = [subprocess.run([os.environ["MESSY_DATETIMES_NODE"], "-p", "process.version"], capture_output=True,
                               text=True).stdout.strip(),
                json.loads((Path(os.environ["NODE_PATH"]) / "chrono-node" / "package.json").read_text())["version"]]
    assert node[0] == "v" + CONFIGS["jsdate-null"]["version"].split()[-1]
    assert node[1] == CONFIGS["chrononode-null"]["version"]


@pytest.mark.parametrize("config,value,want", GOLDEN, ids=[f"{c}:{v}" for c, v, _ in GOLDEN])
def test_golden(direct, config, value, want):
    answers, _ = direct
    assert answer_date(config, answers[config][value], value) == want


@pytest.mark.parametrize("case", CASES, ids=[f"{c['system']}:{c['id']}" for c in CASES])
def test_readings_and_twins(case):
    """the recorded readings are the string's readings; each twin has exactly the reading it was built for"""
    rd = {k: v.isoformat() for k, v in readings(case["input"]).items()}
    assert rd == case["recorded_readings"]
    assert len(set(rd.values())) >= 2
    for target, t in case["twins"].items():
        assert list(readings(t)) == [target], (t, readings(t))


@pytest.mark.parametrize("case", CASES, ids=[f"{c['system']}:{c['id']}" for c in CASES])
def test_case(direct, case):
    """the configuration, called directly, answers as recorded, and the class follows"""
    answers, _ = direct
    config = case["system"]
    a = answers[config]
    assert (a[case["input"]] is not None) == (case["recorded_answer"] is not None), (a[case["input"]], case["recorded_answer"])
    klass, got = classify(config, case, answers)
    want_date = case["recorded_answer_date"]
    if got == NONDATE:
        assert want_date is None and case["recorded_answer"] is not None
    else:
        assert (got.isoformat() if got else None) == want_date, (a[case["input"]], case["recorded_answer"])
    if klass.startswith("no_answer"):
        assert {k: a[t] is not None for k, t in case["twins"].items()} == case["recorded_twin_answered"]
    assert klass == case["recorded_class"]
