"""
inferrers.py: the deterministic column inferrers of the column tier: each reads a column's first k prompt strings,
infers a format or a type, and reads the column's held-out strings.

    hi-dateinfer   hidateinfer.infer on the k values (a strptime format), then datetime.strptime on each held-out string
                   (the maintained fork of dateinfer, which does not import on Python 3)
    lubridate      R lubridate parse_date_time with a documented broad orders set (56 orders), its formats trained on
                   the k values instead of on the strings it reads (runners/lubridate_worker.R); English month names
    pandas         pandas.to_datetime(errors="coerce") on the column, the k values followed by the held-out strings: the
                   format is the one pandas guesses from the first value, so k is nominal; a raise answers nothing
    pandas-utc     the same with utc=True (the default raises on a column whose offsets differ)
    polars         polars.read_csv(try_parse_dates=True, infer_schema_length=k, ignore_errors=True) on the column
                   written as one CSV column: typed on the k values; a held-out value that does not convert is no answer
    duckdb         DuckDB read_csv with its defaults on the same file (TimeZone UTC): its sniffer reads the whole file
                   (under its sample of 20,480 rows), so the held-out strings take part in the typing, one format per file

Per-value parsers, for comparison on the same columns: they infer nothing and read no k values.

    dateparser         the paper's dateparser-null call (runners/python_parsers.py) on each held-out string, with the
                       paper's reference time (2026-10-18T09:00:00+02:00, Europe/Zurich)
    dateparser-strict  the same with STRICT_PARSING (a date missing its day, month or year is no answer)

A per-value parser reads each string once: its answer and its call's time stand at every k the column enters (the k
values change nothing); one untimed call loads the library's language data first.

An answer is the library's result written as ISO 8601, with an offset when the result carries one; a result that is
not a date or a datetime (text, a time alone, a number) is no answer. Each system runs single-threaded in this process,
lubridate in one R subprocess (MESSY_DATETIMES_RSCRIPT, default Rscript):

    with Inferrer.open("polars") as inf:
        r = inf.run(k_values, held_out)        # Result(answers, infer_s, parse_s, detail)
"""
import csv
import os
import subprocess
import tempfile
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime
from importlib import resources
from time import perf_counter
from typing import List, Optional

SYSTEMS = ("hi-dateinfer", "lubridate", "pandas", "pandas-utc", "polars", "duckdb", "dateparser", "dateparser-strict")
PER_VALUE = {"dateparser": "dateparser-null", "dateparser-strict": "dateparser-strict"}   # system -> parser configuration
PAPER_NOW_MS, PAPER_TZ = 1792306800000, "Europe/Zurich"      # 2026-10-18T09:00:00+02:00, the paper's reference time
CONDITIONS = {"hi-dateinfer": "infer on the k values, strptime per held-out string",
              "lubridate": "parse_date_time, 56 orders, formats trained on the k values, exact, tz UTC, locale C",
              "pandas": "to_datetime(errors='coerce') on the k values then the held-out strings",
              "pandas-utc": "to_datetime(errors='coerce', utc=True) on the k values then the held-out strings",
              "polars": "read_csv(try_parse_dates=True, infer_schema_length=k, ignore_errors=True)",
              "duckdb": "read_csv defaults (header, comma, double quote), TimeZone UTC, threads 1",
              "dateparser": "per value: parse(s, settings={RELATIVE_BASE: the paper's now}); no k values read",
              "dateparser-strict": "per value: parse(s, settings={RELATIVE_BASE: the paper's now, STRICT_PARSING: True}); "
                                   "no k values read"}


@dataclass
class Result:
    answers: List[Optional[str]]
    infer_s: float
    parse_s: float
    detail: dict = field(default_factory=dict)


def iso(x) -> Optional[str]:
    """a library's value as ISO 8601: a datetime (with its offset, if it has one) or a date; anything else is no answer"""
    if isinstance(x, (datetime, date)):
        return x.isoformat()
    return None


def write_column(path: str, values: List[str]):
    """the values as one CSV column under the header v (comma, double quote: quoted only where a value needs it)"""
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["v"])
        w.writerows([v] for v in values)


class Inferrer:
    name = None

    @staticmethod
    def open(system: str) -> "Inferrer":
        cls = {"hi-dateinfer": HiDateinfer, "lubridate": Lubridate, "pandas": Pandas, "pandas-utc": Pandas,
               "polars": Polars, "duckdb": DuckDB, "dateparser": PerValue, "dateparser-strict": PerValue}[system]
        return cls(system)

    def __init__(self, system: str):
        self.name = system
        self.tmp = None

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="messy_infer_")
        return self

    def __exit__(self, *exc):
        self.tmp.cleanup()

    def csv_file(self, values: List[str]) -> str:
        path = os.path.join(self.tmp.name, "column.csv")
        write_column(path, values)
        return path

    def versions(self) -> dict:
        raise NotImplementedError

    def run(self, k_values: List[str], held: List[str]) -> Result:
        raise NotImplementedError


class PaperZone(Inferrer):
    """an inferrer whose answers depend on the process's local time zone: it runs in the paper's, wherever it runs"""

    def __enter__(self):
        from messy_datetimes.runners.parsers import set_local_zone
        self.tz_before = os.environ.get("TZ")
        set_local_zone(PAPER_TZ)
        return super().__enter__()

    def __exit__(self, *exc):
        import time
        if self.tz_before is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self.tz_before
        time.tzset()
        super().__exit__(*exc)


class HiDateinfer(PaperZone):
    """strptime's %Z reads the local zone's names only (CET and CEST in the paper's zone)"""

    def versions(self):
        from importlib.metadata import version
        return {"hi-dateinfer": version("hi-dateinfer")}

    def run(self, k_values, held):
        from hidateinfer import infer
        t0 = perf_counter()
        try:
            fmt, error = infer(list(k_values)), None
        except Exception as e:                                  # an inference that fails reads nothing
            fmt, error = None, f"{type(e).__name__}: {e}"[:200]
        t1 = perf_counter()
        answers = []
        for s in held:
            try:
                answers.append(datetime.strptime(s, fmt).isoformat())
            except Exception:
                answers.append(None)
        t2 = perf_counter()
        return Result(answers, t1 - t0, t2 - t1, {"format": fmt, "raised": error})


class Pandas(Inferrer):
    def __init__(self, system):
        super().__init__(system)
        self.utc = system == "pandas-utc"

    def versions(self):
        import pandas
        return {"pandas": pandas.__version__}

    def run(self, k_values, held):
        import pandas as pd
        from pandas.tseries.api import guess_datetime_format
        column = pd.Series(list(k_values) + list(held), dtype=object)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")                    # pandas warns on every day-first guess
            t0 = perf_counter()
            try:
                guess = guess_datetime_format(k_values[0])    # the guess to_datetime makes on the first value
            except Exception:
                guess = None
            t1 = perf_counter()
            try:
                out, error = pd.to_datetime(column, errors="coerce", utc=self.utc), None
            except Exception as e:                             # e.g. offsets that differ without utc=True
                out, error = None, f"{type(e).__name__}: {e}"[:200]
        t2 = perf_counter()
        if out is None:
            answers = [None] * len(held)
        else:
            answers = [None if pd.isna(x) else x.isoformat() for x in out.iloc[len(k_values):]]
        return Result(answers, t1 - t0, (t2 - t1) * len(held) / len(column),
                      {"format": guess, "raised": error, "parse_s_column": t2 - t1})


class Polars(Inferrer):
    def versions(self):
        import polars
        return {"polars": polars.__version__}

    def run(self, k_values, held):
        import polars as pl
        path = self.csv_file(list(k_values) + list(held))
        opts = dict(try_parse_dates=True, infer_schema_length=len(k_values), ignore_errors=True)
        t0 = perf_counter()
        typed = pl.read_csv(path, n_rows=len(k_values), **opts).schema["v"]   # the type the k values give
        t1 = perf_counter()
        try:
            df, error = pl.read_csv(path, **opts), None
        except Exception as e:
            df, error = None, f"{type(e).__name__}: {e}"[:200]
        t2 = perf_counter()
        dtype = None if df is None else df.schema["v"]
        # written by Polars itself: a year Python's datetime cannot hold (year 0) stays an answer
        if df is not None and dtype == pl.Date:
            answers = df["v"].dt.to_string("%Y-%m-%d").to_list()[len(k_values):]
        elif df is not None and isinstance(dtype, pl.Datetime):
            fmt = "%Y-%m-%dT%H:%M:%S%.f" + ("%:z" if dtype.time_zone else "")
            answers = df["v"].dt.to_string(fmt).to_list()[len(k_values):]
        else:
            answers = [None] * len(held)
        n = len(k_values) + len(held)
        return Result(answers, t1 - t0, (t2 - t1) * len(held) / n,
                      {"type": str(dtype), "type_on_k": str(typed), "raised": error, "parse_s_column": t2 - t1})


DUCKDB_ISO = {"DATE": "strftime(v, '%Y-%m-%d')", "TIMESTAMP": "strftime(v, '%Y-%m-%dT%H:%M:%S.%f')",
              "TIMESTAMP WITH TIME ZONE": "strftime(v, '%Y-%m-%dT%H:%M:%S.%f') || '+00:00'"}   # TimeZone is UTC


class DuckDB(Inferrer):
    def __enter__(self):
        import duckdb
        super().__enter__()
        self.con = duckdb.connect(config={"threads": 1})
        self.con.execute("SET TimeZone='UTC'")
        return self

    def __exit__(self, *exc):
        self.con.close()
        super().__exit__(*exc)

    def versions(self):
        import duckdb
        return {"duckdb": duckdb.__version__}

    def run(self, k_values, held):
        path = self.csv_file(list(k_values) + list(held))
        args = f"'{path}', header = true, delim = ',', quote = '\"', escape = '\"'"
        t0 = perf_counter()
        columns, date_format, timestamp_format = self.con.execute(
            f"SELECT Columns, DateFormat, TimestampFormat FROM sniff_csv({args})").fetchone()
        t1 = perf_counter()
        # a date or datetime is written by DuckDB itself (a year Python's datetime cannot hold stays an answer)
        typ = columns[0]["type"] if columns else None
        expr = DUCKDB_ISO.get(typ, "v")
        try:
            values, error = [r[0] for r in self.con.execute(f"SELECT {expr} FROM read_csv({args})").fetchall()], None
        except Exception as e:                                 # a value the sniffed type cannot hold
            values, error = None, f"{type(e).__name__}: {e}"[:200]
        t2 = perf_counter()
        if values is None:
            answers = [None] * len(held)
        elif typ in DUCKDB_ISO:
            answers = values[len(k_values):]
        else:                                                  # text, a time alone, a number: no answer
            answers = [iso(v) for v in values[len(k_values):]]
        n = len(k_values) + len(held)
        return Result(answers, t1 - t0, (t2 - t1) * len(held) / n,
                      {"type": columns[0]["type"] if columns else None, "date_format": date_format,
                       "timestamp_format": timestamp_format, "raised": error, "parse_s_column": t2 - t1})


class PerValue(PaperZone):
    """a per-value parser of the paper (PER_VALUE): each held-out string read once, its answer and time reused at every k"""

    def __init__(self, system):
        super().__init__(system)
        self.config = PER_VALUE[system]
        self.seen = {}                                          # string -> (answer, seconds of its call)

    def __enter__(self):
        from zoneinfo import ZoneInfo
        from messy_datetimes.runners import python_parsers
        super().__enter__()
        now = datetime.fromtimestamp(PAPER_NOW_MS / 1000, ZoneInfo(PAPER_TZ)).replace(tzinfo=None)
        self.f = python_parsers.make(self.config, now)
        self.f("2026-10-18")                                    # untimed: loads the language data
        return self

    def versions(self):
        from importlib.metadata import version
        return {d: version(d) for d in ("dateparser", "regex", "tzlocal", "python-dateutil")}

    def run(self, k_values, held):
        fresh = 0
        for s in held:
            if s not in self.seen:
                t0 = perf_counter()
                a = self.f(s)
                self.seen[s] = (a, perf_counter() - t0)
                fresh += 1
        return Result([self.seen[s][0] for s in held], 0.0, sum(self.seen[s][1] for s in held),
                      {"read_now": fresh, "reused": len(held) - fresh})


def rscript() -> str:
    return os.environ.get("MESSY_DATETIMES_RSCRIPT", "Rscript")


class Lubridate(Inferrer):
    def __enter__(self):
        super().__enter__()
        worker = str(resources.files("messy_datetimes.runners") / "lubridate_worker.R")
        env = {**os.environ, "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}
        self.p = subprocess.Popen([rscript(), "--vanilla", worker], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=env)
        return self

    def __exit__(self, *exc):
        try:
            self.p.stdin.write("QUIT\n")
            self.p.stdin.close()
            self.p.wait(timeout=30)
        except Exception:
            self.p.kill()
        super().__exit__(*exc)

    def versions(self):
        out = subprocess.run([rscript(), "--vanilla", "-e",
                              'cat(R.version$major, R.version$minor, as.character(packageVersion("lubridate")), '
                              'as.character(packageVersion("timechange")))'], capture_output=True, text=True, timeout=120)
        major, minor, lub, tc = out.stdout.split()
        return {"R": f"{major}.{minor}", "lubridate": lub, "timechange": tc}

    def run(self, k_values, held):
        if any("\n" in s or "\r" in s for s in list(k_values) + list(held)):
            raise ValueError("a value holds a line break: the worker reads one value per line")
        self.p.stdin.write(f"TASK\t{len(k_values)}\t{len(held)}\n" + "".join(s + "\n" for s in k_values)
                           + "".join(s + "\n" for s in held))
        self.p.stdin.flush()
        head = self.p.stdout.readline().rstrip("\n").split("\t")
        if head[0] != "OK":
            raise RuntimeError(f"the lubridate worker answered {head!r}")
        answers = [self.p.stdout.readline().rstrip("\n") for _ in held]
        formats = head[3].split("\x1f") if len(head) > 3 and head[3] else []
        return Result([None if a == "NA" else a for a in answers], float(head[1]), float(head[2]),
                      {"formats": formats[:5], "formats_n": len(formats)})
