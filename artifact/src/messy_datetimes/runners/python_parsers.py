"""
python_parsers.py: the Python parser configurations, each the call the paper ran (bench_py.make in the timing harness,
timings/harness/bench_py.py), with the run's fixed reference time as the parser's "now".

    f = make("dateparser-strict", now)        # now: naive local datetime (the run's --now in the run's --timezone)
    f("13-10-2025")                           # "2025-10-13T00:00:00", or None for no answer

Every function returns the ISO string the library gives (datetime.isoformat()) or None when it raises or declines.

strict=True (the `ambiguous` verb) keeps "no answer" for what the library documents as a failed parse: the exception
types of parse_errors(), or its own NULL / NaT / None. Any other exception (an API change, a broken connection, a
missing module) propagates, so that a harness error aborts the run instead of passing for "no answer". The default,
strict=False, is the paper's call (any exception is no answer) and leaves every answer of `run` unchanged.
"""
from datetime import datetime, timezone
from itertools import product

CONFIGS = ["dateutil-null", "dateutil-fuzzy", "dateutil-best_effort", "dateutil-best_effort_fuzzy",
           "dateparser-null", "dateparser-strict", "fuzzydate-null", "duckdb-try_cast", "duckdb-strptime",
           # benchmark-focused brief, Step 2 (2026-11-11): two database casts and two dataframe readers
           "postgres-mdy", "postgres-dmy", "pandas-null", "pandas-dayfirst", "polars-null",
           # review of 2026-11-18: two more database engines, each in two configurations
           "mysql-cast", "mysql-strict", "sqlite-datetime", "sqlite-auto"]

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


def parse_errors(config: str) -> tuple:
    """
    :param config: one of CONFIGS
    :return: the exception types the library documents for a value it cannot parse (strict mode's "no answer")
    """
    lib = config.split("-")[0]
    if lib == "dateutil":            # dateutil.parser.parse: ParserError (a ValueError) for an unknown format or an
        return (ValueError, OverflowError)   # impossible date; OverflowError past the largest C integer
    if lib == "fuzzydate":           # fuzzydate.to_datetime: ValueError when the string cannot be read
        return (ValueError,)
    if lib == "pandas":              # to_datetime(errors="coerce"): NaT; DateParseError and OutOfBoundsDatetime are
        return (ValueError, OverflowError)   # ValueErrors where coerce does not reach
    if lib == "polars":              # str.to_datetime(strict=False): null; ComputeError when no format can be inferred
        import polars as pl
        return (pl.exceptions.ComputeError, pl.exceptions.InvalidOperationError)
    if lib == "postgres":            # class 22 (data exception): invalid_datetime_format, datetime_field_overflow, ...
        import psycopg
        return (psycopg.errors.DataError,)
    if lib == "mysql":               # CAST answers NULL with a warning; a data error where the server raises one
        import mysql.connector
        return (mysql.connector.errors.DataError,)
    return ()                        # dateparser (None), DuckDB TRY_CAST / try_strptime (NULL), SQLite (NULL)


def make(config: str, now: datetime = None, strict: bool = False):
    """
    :param config: one of CONFIGS
    :param now: the reference time, naive, in the run's local zone; None for the library's own clock
    :param strict: no answer only for the library's documented parse failures (parse_errors); any other exception
        propagates (a harness error). False: any exception is no answer, the paper's call
    :return: parse(s) -> ISO string or None. With strict=True, f.notes holds the messages the library attached to
        the last call (MySQL's warnings, PostgreSQL's notices); Python warnings are left to the caller to record
    """
    rejects = parse_errors(config) if strict else Exception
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
                        except rejects:
                            continue
                    return None
                return parse(s, **kw).isoformat()
            except rejects:
                return None
        return f

    if config in ("dateparser-null", "dateparser-strict"):    # strict: STRICT_PARSING refuses a date missing a part
        from dateparser import parse
        st = {"STRICT_PARSING": True} if config == "dateparser-strict" else {}

        def f(s):
            try:
                d = parse(s, settings=st or None) if now is None else parse(s, settings={"RELATIVE_BASE": now, **st})
                return None if d is None else d.isoformat()
            except rejects:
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
            except rejects:
                return None
            except BaseException as e:
                if isinstance(e, (KeyboardInterrupt, SystemExit)) or (strict and isinstance(e, Exception)):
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
                if strict and isinstance(v, str):
                    # a timestamp outside Python's years comes back as DuckDB's text ('0002-11-30 (BC) 00:00:00' for
                    # -1-11-30): strict mode keeps DuckDB's answer; the paper's call (strict=False) lost it as no
                    # answer (str has no isoformat), and stays as it was
                    return v
                return None if v is None else v.isoformat()
            except rejects:
                return None
        return f
    if config.startswith("postgres"):
        # one statement per value on an autocommit connection; the session time zone is UTC whatever the run's zone, so
        # every answer ends in +00:00 (a timestamptz always carries the session's zone). The server: libpq's environment
        # (PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE) when PGHOST is set, else a throwaway cluster started from
        # MESSY_DATETIMES_PG_BIN (the image sets it); nothing is created in the database
        import re

        import psycopg
        con = psycopg.connect(_postgres_dsn(), autocommit=True)
        con.execute("SET timezone = 'UTC'")
        con.execute("SET datestyle = '%s'" % {"postgres-mdy": "ISO, MDY", "postgres-dmy": "ISO, DMY"}[config])
        if strict:
            con.add_notice_handler(lambda d: f.notes.append(d.message_primary))

        def f(s):
            f.notes = []
            try:
                v = con.execute("SELECT (%s::text)::timestamptz::text", [s]).fetchone()[0]
            except rejects:
                return None
            if v is None:
                return None
            return re.sub(r"([+-]\d{2})$", r"\1:00", v.replace(" ", "T", 1))   # +00 -> +00:00
        f.server_version = con.execute("SHOW server_version").fetchone()[0]
        return f
    if config.startswith("sqlite"):
        # SQLite has no datetime type: its date and time function reads the value. NULL is no answer. The function
        # returns UTC text without an offset; the answer carries +00:00 only when the value ends in a zone suffix the
        # function reads (Z or [+-]HH:MM, sqlite.org/lang_datefunc.html), so that a value without one stays zoneless
        import re
        import sqlite3
        con = sqlite3.connect(":memory:")
        sql = "SELECT datetime(?)" if config == "sqlite-datetime" else "SELECT datetime(?, 'auto')"
        offset = re.compile(r"(?:Z|[+-]\d{2}:\d{2})\s*$", re.I)

        def f(s):
            try:
                v = con.execute(sql, [s]).fetchone()[0]
            except rejects:
                return None
            return None if v is None else v.replace(" ", "T", 1) + ("+00:00" if offset.search(s) else "")
        f.server_version = sqlite3.sqlite_version
        return f
    if config.startswith("mysql"):
        # SELECT CAST(%s AS DATETIME(6)), one statement per value, sql_mode as installed. mysql-cast takes any answer
        # that is not NULL; mysql-strict takes none that raises warning 1292 (MySQL truncated the value: the error an
        # INSERT raises under STRICT_TRANS_TABLES). DATETIME has no zone: MySQL converts a value with a UTC offset to
        # the session's zone and returns the others as written, so the value is cast in two sessions (time_zone
        # '+00:00' and '+05:00') and the answer carries +00:00 only when the two differ. The server: MYSQL_HOST (and
        # MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD) when set, else a throwaway server started from
        # MESSY_DATETIMES_MYSQL_BIN (the image sets it); nothing is created in the server
        import mysql.connector
        strict_mode, strict = strict, config == "mysql-strict"
        kw = _mysql_connection()

        def session(zone):
            con = mysql.connector.connect(**kw)
            cur = con.cursor()
            cur.execute("SET time_zone = %s", [zone])
            return con, cur
        (con0, cur0), (con5, cur5) = session("+00:00"), session("+05:00")

        def cast(cur, s, warnings):
            try:
                cur.execute("SELECT CAST(%s AS DATETIME(6))", [s])
                v = cur.fetchone()[0]
                if strict_mode and cur is cur0:                 # strict mode: every warning, kept as a note
                    cur.execute("SHOW WARNINGS")
                    shown = cur.fetchall()
                    f.notes = [f"{w[0]} {w[1]}: {w[2]}" for w in shown]
                    return v, (sum(w[1] == 1292 for w in shown) if warnings and v is not None else 0)
                if warnings and v is not None:
                    cur.execute("SHOW WARNINGS")
                    return v, sum(w[1] == 1292 for w in cur.fetchall())
                return v, 0
            except rejects:
                try:
                    cur.fetchall()
                except Exception:
                    pass
                return None, 1

        def f(s):
            f.notes = []
            v, w = cast(cur0, s, strict)
            if v is None or w or not hasattr(v, "isoformat"):
                return None
            v5, _ = cast(cur5, s, False)
            return v.isoformat() + ("+00:00" if v5 != v else "")
        cur0.execute("SELECT VERSION()")
        f.server_version = cur0.fetchone()[0]
        f._connections = (con0, con5)
        return f

    if config.startswith("pandas"):
        # pandas takes a missing date part from the process clock (a time alone gets today's date), not from `now`
        import warnings

        import pandas as pd
        kw = {"dayfirst": True} if config == "pandas-dayfirst" else {}

        def f(s):
            try:
                with warnings.catch_warnings():              # "Parsing dates in %d/%m/%Y format when dayfirst=False ..."
                    if not strict:                           # strict: the caller records them
                        warnings.simplefilter("ignore")
                    v = pd.to_datetime(s, errors="coerce", **kw)
            except rejects:
                return None
            return None if v is pd.NaT or v is None else v.isoformat()
        return f

    if config == "polars-null":
        import polars as pl

        def f(s):
            try:
                v = pl.Series([s]).str.to_datetime(strict=False)[0]
            except rejects:
                return None
            return None if v is None else v.isoformat()
        return f
    raise ValueError(f"not a Python parser configuration: {config}")


_PG = {}


def _postgres_dsn() -> str:
    """libpq's environment when PGHOST is set; else one throwaway cluster per process, on a unix socket in a temporary
    directory, started with the binaries of MESSY_DATETIMES_PG_BIN and stopped at exit. PostgreSQL does not run as
    root: there, the cluster belongs to the user `postgres` (runuser)."""
    import atexit
    import os
    import shutil
    import subprocess
    import tempfile
    if os.environ.get("PGHOST"):
        return ""
    if "dsn" in _PG:
        return _PG["dsn"]
    bin_ = os.environ.get("MESSY_DATETIMES_PG_BIN")
    if not bin_:
        raise SystemExit("postgres-*: set PGHOST (and PGUSER, PGPASSWORD, PGDATABASE) to a PostgreSQL server, or "
                         "MESSY_DATETIMES_PG_BIN to the directory of initdb and pg_ctl (the image sets it)")
    d = tempfile.mkdtemp(prefix="mdt_pg_")
    root = hasattr(os, "geteuid") and os.geteuid() == 0
    pre = ["runuser", "-u", "postgres", "--"] if root else []
    if root:
        shutil.chown(d, "postgres")
    env = dict(os.environ)
    wrapper = os.environ.get("MESSY_DATETIMES_NSS_WRAPPER")
    if not root and wrapper:
        import pwd
        try:
            pwd.getpwuid(os.geteuid())
        except KeyError:                      # docker run --user: initdb and postgres look the user up by name
            for name, line in (("passwd", f"reviewer:x:{os.geteuid()}:{os.getegid()}::{d}:/bin/sh"),
                               ("group", f"reviewer:x:{os.getegid()}:")):
                with open(os.path.join(d, name), "w") as f:
                    f.write(line + "\n")
            env.update(LD_PRELOAD=wrapper, NSS_WRAPPER_PASSWD=os.path.join(d, "passwd"),
                       NSS_WRAPPER_GROUP=os.path.join(d, "group"))

    def run(*c):
        try:
            subprocess.run(pre + list(c), check=True, capture_output=True, text=True, env=env)
        except subprocess.CalledProcessError as e:
            raise SystemExit(f"postgres-*: {os.path.basename(c[0])} failed: {(e.stderr or e.stdout).strip()[-500:]}")
    run(os.path.join(bin_, "initdb"), "-D", os.path.join(d, "data"), "-A", "trust", "-E", "UTF8", "--locale=C",
        *(["-U", "postgres"]))
    run(os.path.join(bin_, "pg_ctl"), "-D", os.path.join(d, "data"), "-w", "-l", os.path.join(d, "log"),
        "-o", f"-c listen_addresses='' -c unix_socket_directories='{d}' -c fsync=off", "start")

    def stop():
        subprocess.run(pre + [os.path.join(bin_, "pg_ctl"), "-D", os.path.join(d, "data"), "-m", "immediate", "stop"],
                       capture_output=True, env=env)
        shutil.rmtree(d, ignore_errors=True)
    atexit.register(stop)
    _PG["dsn"] = f"host={d} user=postgres dbname=postgres"
    return _PG["dsn"]


_MYSQL = {}


def _mysql_connection() -> dict:
    """the connector's arguments: MYSQL_HOST and its companions when set; else one throwaway server per process, on a
    unix socket in a temporary directory, initialised and started with the mysqld of MESSY_DATETIMES_MYSQL_BIN (root
    without a password, no network) and stopped at exit"""
    import atexit
    import os
    import shutil
    import subprocess
    import tempfile
    import time
    if os.environ.get("MYSQL_HOST"):
        kw = {"host": os.environ["MYSQL_HOST"], "port": int(os.environ.get("MYSQL_PORT", "3306")),
              "user": os.environ.get("MYSQL_USER", "root"), "autocommit": True, "charset": "utf8mb4"}
        if os.environ.get("MYSQL_PASSWORD"):
            kw["password"] = os.environ["MYSQL_PASSWORD"]
        return kw
    if "kw" in _MYSQL:
        return _MYSQL["kw"]
    bin_ = os.environ.get("MESSY_DATETIMES_MYSQL_BIN")
    if not bin_:
        raise SystemExit("mysql-*: set MYSQL_HOST (and MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD) to a MySQL server, or "
                         "MESSY_DATETIMES_MYSQL_BIN to the directory of mysqld (the image sets it)")
    d = tempfile.mkdtemp(prefix="mdt_my_")
    base = os.path.dirname(os.path.abspath(bin_))
    common = [os.path.join(bin_, "mysqld"), "--no-defaults", f"--basedir={base}", f"--datadir={os.path.join(d, 'data')}"]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        common.append("--user=root")                                  # mysqld refuses root unless told so
    subprocess.run(common + ["--initialize-insecure"], check=True, capture_output=True, text=True)
    sock = os.path.join(d, "s")
    proc = subprocess.Popen(common + ["--skip-networking", "--mysqlx=OFF", f"--socket={sock}", f"--pid-file={os.path.join(d, 'pid')}",
                                      f"--log-error={os.path.join(d, 'log')}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop():
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except Exception:
            proc.kill()
        shutil.rmtree(d, ignore_errors=True)
    atexit.register(stop)
    import mysql.connector
    kw = {"unix_socket": sock, "user": "root", "autocommit": True, "charset": "utf8mb4"}
    for _ in range(120):
        try:
            mysql.connector.connect(**kw).close()
            break
        except Exception:
            if proc.poll() is not None:
                raise SystemExit("mysql-*: mysqld stopped at start: " + open(os.path.join(d, "log")).read()[-600:])
            time.sleep(0.5)
    else:
        raise SystemExit("mysql-*: the throwaway server did not come up in 60 s")
    _MYSQL["kw"] = kw
    return kw


def versions(config: str) -> dict:
    """the installed versions of the libraries a configuration calls"""
    from importlib.metadata import PackageNotFoundError, version
    dist = {"dateutil": "python-dateutil", "dateparser": "dateparser", "fuzzydate": "fuzzy-date", "duckdb": "duckdb",
            "postgres": "psycopg", "pandas": "pandas", "polars": "polars",
            "mysql": "mysql-connector-python"}
    if config.startswith("sqlite"):                # the standard library's module; the engine's version is its own
        import sqlite3
        return {"sqlite": sqlite3.sqlite_version}
    name = dist[config.split("-")[0]]
    try:
        return {name: version(name)}
    except PackageNotFoundError:
        return {name: None}
