"""
parsers.py: run one parser configuration over a list of strings, one value at a time, timing each value.

Python configurations run in this process; DataPrep runs in its own Python 3.10 environment, the Node parsers under
node, the JVM parsers under java, each as one subprocess fed one value at a time. Where the runtimes live comes from
the environment (the Docker image sets all of them):

    MESSY_DATETIMES_NODE                 node binary (default: node); NODE_PATH must reach chrono-node
    MESSY_DATETIMES_JAVA                 java binary (default: java)
    MESSY_DATETIMES_JAVA_OPTS            JVM options (default: -Xmx8g)
    MESSY_DATETIMES_JVM_CLASSPATH        compiled runners (ParserRun, ParserBench, the servers) + natty 0.13 + CoreNLP
                                         4.5.7 with its models + the HeidelTime jar
    MESSY_DATETIMES_HEIDELTIME_CLASSPATH compiled runners + HeidelTime 2.2.1 + CoreNLP 3.9.2 (HeidelTime's own)
    MESSY_DATETIMES_HEIDELTIME_CONFIG    HeidelTime's config.props (the standalone release's, unchanged)
    MESSY_DATETIMES_DATAPREP_PYTHON      python of the DataPrep 0.4.4 environment (default: /opt/dataprep/bin/python)

    answers = run_parser("dateparser-null", ["13-10-2025", "Mar 2024"], now_ms=1792306800000, tz="Europe/Zurich")
    # [(answer or None, ms), ...] in input order
"""
import base64
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager, nullcontext
from datetime import datetime
from importlib import resources
from pathlib import Path
from time import perf_counter
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo

from messy_datetimes.runners import python_parsers

NODE = {"chrononode-null", "jsdate-null"}
JVM = {"javatime-iso", "javatime-formats", "natty-null", "sutime-nodct", "sutime-dct", "heideltime-nodct"}
DATAPREP = {"dataprep-null"}
PYTHON = set(python_parsers.CONFIGS)
ALL = PYTHON | NODE | JVM | DATAPREP


def runtime_of(config: str) -> str:
    return ("python" if config in PYTHON else "node" if config in NODE else "jvm" if config in JVM
            else "python3.10" if config in DATAPREP else None)


def _here(name: str) -> str:
    return str(resources.files("messy_datetimes.runners").joinpath(name))


def _env(tz: str) -> dict:
    return {**os.environ, "TZ": tz}


def set_local_zone(tz: str):
    """make tz the local time zone of this process (the TZ every runtime of the paper's runs had)"""
    os.environ["TZ"] = tz
    if hasattr(time, "tzset"):
        time.tzset()


@contextmanager
def stderr_to_devnull():
    """file descriptor 2 to /dev/null for the block: native code (fuzzydate's Rust panic hook) writes there directly"""
    sys.stderr.flush()
    saved, devnull = os.dup(2), os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull, 2)
        yield
    finally:
        sys.stderr.flush()
        os.dup2(saved, 2)
        os.close(saved)
        os.close(devnull)


def _python(config, inputs, now_ms, tz, warmup):
    set_local_zone(tz)
    now = None if now_ms is None else datetime.fromtimestamp(now_ms / 1000, ZoneInfo(tz)).replace(tzinfo=None)
    f = python_parsers.make(config, now)
    panics = getattr(f, "rust_panics", None)                 # fuzzydate: one summary line instead of a panic per value
    with stderr_to_devnull() if panics is not None else nullcontext():
        for s in inputs[:warmup]:
            f(s)
        if panics is not None:
            panics.clear()
        out = []
        for s in inputs:
            t0 = perf_counter()
            a = f(s)
            out.append((a, 1000 * (perf_counter() - t0)))
    if panics:
        value, message = panics[0]
        print(f"{config}: {len(panics)} of {len(inputs)} values made fuzzydate's Rust core panic, no answer (as in the "
              f"paper's runs); the first, {value!r}: {message}", file=sys.stderr)
    return out


def _feed(cmd, lines, env, decode) -> List[Tuple[Optional[str], float]]:
    """run cmd with the lines on stdin; one output line per input line"""
    p = subprocess.run(cmd, input="".join(l + "\n" for l in lines), capture_output=True, text=True, env=env,
                       encoding="utf-8")
    if p.returncode != 0:
        raise SystemExit(f"{' '.join(cmd[:3])} ... failed ({p.returncode}): {p.stderr[-2000:]}")
    out = [decode(l) for l in p.stdout.splitlines() if l.strip()]
    if len(out) != len(lines):
        raise SystemExit(f"{cmd[0]}: {len(out)} answers for {len(lines)} values; stderr: {p.stderr[-2000:]}")
    return out


def _json_lines(inputs):
    return [json.dumps({"input": s}, ensure_ascii=True) for s in inputs]


def _from_json(line):
    r = json.loads(line)
    return r["answer"], r["ms"]


def _node(config, inputs, now_ms, tz, warmup):
    node = os.environ.get("MESSY_DATETIMES_NODE", "node")
    cmd = [node, _here("node_parsers.js"), config] + ([str(now_ms)] if now_ms is not None else [])
    out = _feed(cmd, _json_lines(inputs[:warmup] + inputs), _env(tz), _from_json)
    return out[warmup:]


def classpath(cp: str) -> str:
    """a classpath with each dir/* entry expanded to its jars in sorted order (the order of the paper's runs; the
    JVM's own wildcard order is unspecified)"""
    out = []
    for entry in cp.split(os.pathsep):
        if entry.endswith("/*"):
            out += sorted(str(p) for p in Path(entry[:-2]).glob("*.jar"))
        elif entry:
            out.append(entry)
    return os.pathsep.join(out)


def _jvm(config, inputs, now_ms, tz, warmup):
    java = os.environ.get("MESSY_DATETIMES_JAVA", "java")
    opts = os.environ.get("MESSY_DATETIMES_JAVA_OPTS", "-Xmx8g").split()
    if config == "heideltime-nodct":
        cp, conf = os.environ.get("MESSY_DATETIMES_HEIDELTIME_CLASSPATH"), os.environ.get("MESSY_DATETIMES_HEIDELTIME_CONFIG")
        if not cp or not conf:
            raise SystemExit("heideltime-nodct needs MESSY_DATETIMES_HEIDELTIME_CLASSPATH and MESSY_DATETIMES_HEIDELTIME_CONFIG "
                             "(set in the Docker image; see the Dockerfile for how they are built)")
        opts = opts + [f"-Dheideltime.config={conf}"]
    else:
        cp = os.environ.get("MESSY_DATETIMES_JVM_CLASSPATH")
        if not cp:
            raise SystemExit(f"{config} needs MESSY_DATETIMES_JVM_CLASSPATH (set in the Docker image; see the Dockerfile)")
    if now_ms is None:
        now_ms = int(time.time() * 1000)
    lines = [base64.b64encode(s.encode("utf-8")).decode("ascii") for s in inputs[:warmup] + inputs]

    def decode(line):
        b, ns = line.split("\t")
        return (base64.b64decode(b).decode("utf-8") if b else None), int(ns) / 1e6

    out = _feed([java, *opts, "-cp", classpath(cp), "ParserRun", config, str(now_ms)], lines, _env(tz), decode)
    return out[warmup:]


def _dataprep(config, inputs, now_ms, tz, warmup):
    py = os.environ.get("MESSY_DATETIMES_DATAPREP_PYTHON", "/opt/dataprep/bin/python")
    if not Path(py).exists():
        raise SystemExit(f"dataprep-null needs DataPrep 0.4.4 in a Python 3.10 environment: {py} does not exist "
                         "(set MESSY_DATETIMES_DATAPREP_PYTHON; the Docker image has it)")
    out = _feed([py, "-I", _here("dataprep_worker.py")], _json_lines(inputs[:warmup] + inputs), _env(tz), _from_json)
    return out[warmup:]


def run_parser(config: str, inputs: List[str], now_ms: Optional[int], tz: str, warmup: int = 0):
    """
    :param config: a parser configuration (registry parsers.json)
    :param inputs: the strings, as a system reads them
    :param now_ms: the reference time in ms since the epoch, None for the parser's own clock
    :param tz: the local time zone of the run (IANA name)
    :param warmup: number of leading inputs run once, untimed and discarded, before the timed pass
    :return: [(answer or None, ms)] in input order
    """
    runner = {"python": _python, "node": _node, "jvm": _jvm, "python3.10": _dataprep}.get(runtime_of(config))
    if runner is None:
        raise SystemExit(f"not a parser configuration: {config}")
    return runner(config, list(inputs), now_ms, tz, min(warmup, len(inputs)))


def versions(config: str) -> dict:
    """the versions this machine runs for a configuration (the meta's record)"""
    rt = runtime_of(config)
    if rt == "python":
        return python_parsers.versions(config)

    def first_line(cmd):
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            return (p.stdout or p.stderr).strip().splitlines()[0]
        except Exception:
            return None
    if rt == "node":
        node = os.environ.get("MESSY_DATETIMES_NODE", "node")
        v = {"node": first_line([node, "--version"])}
        if config == "chrononode-null":
            v["chrono-node"] = first_line([node, "-e", "console.log(require('chrono-node/package.json').version)"])
        return v
    if rt == "jvm":
        return {"java": first_line([os.environ.get("MESSY_DATETIMES_JAVA", "java"), "-version"])}
    py = os.environ.get("MESSY_DATETIMES_DATAPREP_PYTHON", "/opt/dataprep/bin/python")
    return {"python": first_line([py, "-V"]),
            "dataprep": first_line([py, "-c", "from importlib.metadata import version; print(version('dataprep'))"])}
