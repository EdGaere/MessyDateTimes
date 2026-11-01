"""
python_parsers.py: the Python parser configurations, each the call the paper ran (bench_py.make in the timing harness,
timings/harness/bench_py.py), with the run's fixed reference time as the parser's "now".

    f = make("dateparser-strict", now)        # now: naive local datetime (the run's --now in the run's --timezone)
    f("13-10-2025")                           # "2025-10-13T00:00:00", or None for no answer

Every function returns the ISO string the library gives (datetime.isoformat()) or None when it raises or declines.
"""
from datetime import datetime, timezone
from itertools import product

CONFIGS = ["dateutil-null", "dateutil-fuzzy", "dateutil-best_effort", "dateutil-best_effort_fuzzy",
           "dateparser-null", "dateparser-strict", "fuzzydate-null", "duckdb-try_cast", "duckdb-strptime"]

# the 25 formats of duckdb-strptime (and, in Java pattern syntax, javatime-formats): ISO 8601 variants and month-name
# dates with the day, the month or the year first, space, hyphen or slash separators and 24-hour times
STRPTIME_FORMATS = [
    "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
    "%d %B %Y %H:%M:%S", "%d %B %Y %H:%M", "%d %B %Y", "%d %b %Y %H:%M:%S",
    "%d %b %Y %H:%M", "%d %b %Y", "%B %d %Y %H:%M:%S", "%B %d %Y %H:%M",
    "%B %d %Y", "%b %d %Y %H:%M:%S", "%b %d %Y %H:%M", "%b %d %Y",
    "%d-%B-%Y %H:%M:%S", "%d-%b-%Y %H:%M:%S", "%B-%d-%Y %H:%M:%S",
    "%b-%d-%Y %H:%M:%S", "%d/%B/%Y %H:%M:%S", "%d/%b/%Y %H:%M:%S",
    "%B/%d/%Y %H:%M:%S", "%b/%d/%Y %H:%M:%S", "%Y %B %d %H:%M:%S",
]


def make(config: str, now: datetime = None):
    """
    :param config: one of CONFIGS
    :param now: the reference time, naive, in the run's local zone; None for the library's own clock
    :return: parse(s) -> ISO string or None
    """
    if config.startswith("dateutil"):
        from dateutil.parser import parse
        fuzzy, best_effort = "fuzzy" in config, "best_effort" in config
        kw = {"fuzzy": fuzzy}
        if now is not None:                                  # dateutil's default is today at midnight
            kw["default"] = now.replace(hour=0, minute=0, second=0, microsecond=0)

        def f(s):
            try:
                if best_effort:                              # the first reading the dayfirst x yearfirst sweep gives
                    for df, yf in product([False, True], repeat=2):
                        try:
                            return parse(s, dayfirst=df, yearfirst=yf, **kw).isoformat()
                        except Exception:
                            continue
                    return None
                return parse(s, **kw).isoformat()
            except Exception:
                return None
        return f

    if config in ("dateparser-null", "dateparser-strict"):    # strict: STRICT_PARSING refuses a date missing a part
        from dateparser import parse
        st = {"STRICT_PARSING": True} if config == "dateparser-strict" else {}

        def f(s):
            try:
                d = parse(s, settings=st or None) if now is None else parse(s, settings={"RELATIVE_BASE": now, **st})
                return None if d is None else d.isoformat()
            except Exception:
                return None
        return f

    if config == "fuzzydate-null":
        import fuzzydate as fd

        def f(s):
            # fuzzydate's now is UTC; its Rust core panics (a BaseException) on some non-ASCII strings (CJK, non-ASCII
            # spaces): no answer, the value and the panic kept in f.rust_panics
            try:
                d = fd.to_datetime(s) if now is None else fd.to_datetime(s, now=now.astimezone(timezone.utc))
                return d.isoformat()
            except Exception:
                return None
            except BaseException as e:
                if isinstance(e, (KeyboardInterrupt, SystemExit)):
                    raise
                f.rust_panics.append((s, str(e)))
                return None
        f.rust_panics = []
        return f

    if config.startswith("duckdb"):
        import duckdb
        con = duckdb.connect()
        con.execute("SET threads TO 1")                      # one value per call
        if config == "duckdb-try_cast":
            sql, extra = "SELECT TRY_CAST(? AS TIMESTAMP)", []
        else:
            sql, extra = "SELECT try_strptime(?, ?)", [STRPTIME_FORMATS]

        def f(s):
            try:
                row = con.execute(sql, [s] + extra).fetchone()
                v = row[0] if row else None
                return None if v is None else v.isoformat()
            except Exception:
                return None
        return f
    raise ValueError(f"not a Python parser configuration: {config}")


def versions(config: str) -> dict:
    """the installed versions of the libraries a configuration calls"""
    from importlib.metadata import PackageNotFoundError, version
    dist = {"dateutil": "python-dateutil", "dateparser": "dateparser", "fuzzydate": "fuzzy-date", "duckdb": "duckdb"}
    name = dist[config.split("-")[0]]
    try:
        return {name: version(name)}
    except PackageNotFoundError:
        return {name: None}
