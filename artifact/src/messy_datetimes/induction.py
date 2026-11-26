"""
induction.py: a language model writes the parser instead of answering the values (the column tier's induction mode).

The model reads k values, the same k values the batched prompt shows (transduction), and writes one Python function,
`def parse(s: str) -> str`, which returns the ISO 8601 answer or NONE; the function then reads the k values (fitted)
and the column's held-out values (unseen). The prompt states the output conventions of section "Labelling and validation" verbatim, as the
conventions prompt does, and says nothing of where the values come from, so one prompt serves every composition.

Acceptance: the function runs without an exception on the k values. On an exception the model gets one repair round,
the traceback and nothing else (never an answer, never a label); a second exception leaves the function as written.

The sandbox. A function runs in a separate interpreter (`python -I -S`: no site-packages, so no third-party package,
no user site), fed one value at a time over a pipe, with an environment of two variables (SANDBOX_ENV: the paper's
local zone, Europe/Zurich, and UTF-8) and nothing of the parent's (no key, no path):

    - under bubblewrap (bwrap, when the host lets an unprivileged process run it): no network, no shared IPC, PID or
      UTS namespace; the process sees a read-only /usr and the interpreter's own prefix, /proc, /dev and an empty
      /tmp, and nothing else of the host (no home directory). Without bwrap, `unshare -rn` (when the host
      allows user namespaces) takes the network only; without either, the guards below stand alone. The run records
      which one held ("isolation": bwrap, unshare or none)
    - builtins.open raises, files cannot be written (RLIMIT_FSIZE 0), the socket, ssl, subprocess, multiprocessing,
      ctypes and urllib.request / http.client modules cannot be imported
    - memory is capped (RLIMIT_AS, 1 GiB by default), CPU time as a backstop (RLIMIT_CPU)
    - each call has 2 s (an interval timer inside, for Python loops; the parent's deadline, for a call stuck in C such
      as a runaway regular expression): a call over time is a timeout, no answer, and the interpreter restarts for the
      next value

Each value gives one outcome: an answer (the returned string), or none with the reason (exception, timeout,
not a string, crashed), and the call's time in nanoseconds (perf_counter_ns around the call alone).
"""
import json
import os
import re
import resource
import selectors
import shutil
import subprocess
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple

PROMPT_ID = "induction_conv_1"
SYSTEM = "Never provide a preamble like 'sure', 'of course', 'here is the answer'."
# the output conventions of section "Labelling and validation", verbatim as the conventions prompt (direct1_conv) and the batched prompt
CONV = ("Write the moment each string denotes in ISO 8601: YYYY-MM-DDTHH:MM:SS for a date and time, YYYY-MM-DD for a "
        "date without a time. Keep a fraction of a second exactly as shown. If the string shows a time zone, append it "
        "as an offset +HH:MM or -HH:MM (Z, UTC and GMT are +00:00). If the string does not give a complete calendar date "
        "(day, month and year), answer NONE.")
TASK = ("Write a Python function `def parse(s: str) -> str` that translates one such datetime to ISO-8601 format. "
        + CONV + " The function returns its answer as a string: the ISO 8601 text, or NONE. It will also read other "
        "datetimes like these, which it has not seen. Use only the Python standard library (re and datetime suffice): "
        "no network access, no file access, no third-party packages. Answer with the function's code only, in one "
        "Python code block, nothing else.")
REPAIR = ("The function raised an exception:\n\n{traceback}\n\nWrite the corrected function. Answer with the "
          "function's code only, in one Python code block, nothing else.")
CALL_SECONDS, MEMORY_MB = 2.0, 1024
# the sandbox's whole environment: a function that reads the local zone sees the zone of the paper's parser runs on any
# host, and the pipe is UTF-8; nothing of the parent's environment (an API key, a path) reaches a function
SANDBOX_ENV = {"TZ": "Europe/Zurich", "LANG": "C.UTF-8"}
BLOCKED_MODULES = ("socket", "_socket", "ssl", "_ssl", "subprocess", "_posixsubprocess", "multiprocessing", "ctypes",
                   "_ctypes", "urllib.request", "http.client", "ftplib", "smtplib", "telnetlib", "asyncio")
FENCE = re.compile(r"```(?:[Pp]ython3?|py)?[ \t]*\n(.*?)```", re.S)


def render(values: Sequence[str]) -> Tuple[str, str]:
    """:return: (system prompt, user prompt) of the induction prompt over k values, numbered as the batched prompt"""
    k = len(values)
    lines = "\n".join(f"{i}. {v}" for i, v in enumerate(values, start=1))
    head = "Here is a datetime, numbered:\n\n" if k == 1 else f"Here are {k} datetimes, numbered 1 to {k}, one per line:\n\n"
    return SYSTEM, head + lines + "\n\n" + TASK


def repair_prompt(traceback: str, max_lines: int = 30) -> str:
    """the repair turn: the traceback (its last max_lines lines) and nothing else"""
    return REPAIR.format(traceback="\n".join(traceback.rstrip().splitlines()[-max_lines:]))


def extract_code(reply: Optional[str]) -> Optional[str]:
    """the function's code: the fenced block that defines parse (else the first fenced block), else the reply whole"""
    if not reply:
        return None
    blocks = FENCE.findall(reply)
    for b in blocks:
        if re.search(r"^\s*def\s+parse\s*\(", b, re.M):
            return b.strip("\n")
    if blocks:
        return blocks[0].strip("\n")
    return reply.strip()


# ---- the sandbox: the worker runs in `python -I -S`, the parent feeds it values and keeps the deadline
WORKER = r'''
import builtins, json, signal, sys, time, traceback
_out = sys.stdout
def _say(**kw):
    _out.write(json.dumps(kw) + "\n"); _out.flush()
class _Timeout(BaseException):
    pass
def _alarm(signum, frame):
    raise _Timeout()
signal.signal(signal.SIGALRM, _alarm)
def _no_files(*a, **k):
    raise PermissionError("file access is not allowed")
spec = json.loads(sys.stdin.readline())
for m in spec["blocked"]:
    sys.modules[m] = None
builtins.open = _no_files
ns = {"__name__": "induced"}
try:
    exec(compile(spec["code"], "<parse>", "exec"), ns)
    parse = ns["parse"]
    if not callable(parse):
        raise TypeError("parse is not a function")
except BaseException:
    _say(fatal=traceback.format_exc()); sys.exit(0)
_say(ready=True)
for line in sys.stdin:
    i, s = json.loads(line)
    t0 = time.perf_counter_ns()
    try:
        signal.setitimer(signal.ITIMER_REAL, spec["seconds"])
        a = parse(s)
        signal.setitimer(signal.ITIMER_REAL, 0)
        ns_ = time.perf_counter_ns() - t0
        if isinstance(a, str):
            _say(i=i, answer=a, ns=ns_)
        else:
            _say(i=i, reason="not_a_string", ns=ns_, type=type(a).__name__)
    except _Timeout:
        _say(i=i, reason="timeout", ns=time.perf_counter_ns() - t0)
    except BaseException:
        signal.setitimer(signal.ITIMER_REAL, 0)
        _say(i=i, reason="exception", ns=time.perf_counter_ns() - t0, traceback=traceback.format_exc())
'''

_UNSHARE: Optional[bool] = None


def network_isolation() -> List[str]:
    """['unshare', '-rn'] when this host lets an unprivileged process drop its network, else []"""
    global _UNSHARE
    if _UNSHARE is None:
        exe = shutil.which("unshare")
        _UNSHARE = bool(exe) and subprocess.run([exe, "-rn", "true"], capture_output=True).returncode == 0
    return [shutil.which("unshare"), "-rn"] if _UNSHARE else []


_ISOLATION: Dict[str, Tuple[str, List[str]]] = {}


def interpreter(python: str = None) -> str:
    """the interpreter's absolute path, '..' resolved by name (a sandbox sees only the interpreter's prefix, not the
    directories a relative path passes through); links are kept, so a venv stays a venv"""
    return os.path.normpath(os.path.abspath(python or sys.executable))


def _bwrap(python: str) -> List[str]:
    """the bubblewrap command around `python`: every namespace unshared, no environment, a read-only /usr and the
    interpreter's prefixes, the host's /lib, /lib64, /bin and /sbin as they are (links, or read-only), /proc, /dev and
    an empty /tmp"""
    out = subprocess.run([python, "-I", "-S", "-c", "import sys; print(sys.prefix); print(sys.base_prefix)"],
                         capture_output=True, text=True, timeout=30)
    roots = {os.path.realpath(p) for p in out.stdout.split()}
    roots.add(os.path.dirname(os.path.dirname(os.path.realpath(python))))
    cmd = [shutil.which("bwrap"), "--unshare-all", "--die-with-parent", "--new-session", "--clearenv"]
    for k, v in SANDBOX_ENV.items():
        cmd += ["--setenv", k, v]
    cmd += ["--ro-bind", "/usr", "/usr"]
    for d in ("/lib", "/lib64", "/bin", "/sbin"):
        if os.path.islink(d):
            cmd += ["--symlink", os.readlink(d), d]
        elif os.path.isdir(d):
            cmd += ["--ro-bind", d, d]
    for r in sorted(roots):
        if r != "/usr" and not r.startswith("/usr/"):
            cmd += ["--ro-bind", r, r]
    return cmd + ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--chdir", "/", "--"]


def isolation(python: str = None) -> Tuple[str, List[str]]:
    """
    the strongest wrapper this host allows around `python`, probed once per interpreter under the sandbox's limits
    :return: ("bwrap", the bubblewrap command), else ("unshare", ['unshare', '-rn']: the network only), else
        ("none", [])
    """
    python = interpreter(python)
    if python not in _ISOLATION:
        found = ("none", [])
        if shutil.which("bwrap"):
            try:
                cmd = _bwrap(python)
                if subprocess.run(cmd + [python, "-I", "-S", "-c", "pass"], capture_output=True, timeout=30,
                                  env=SANDBOX_ENV, preexec_fn=_limits(MEMORY_MB, 60)).returncode == 0:
                    found = ("bwrap", cmd)
            except (OSError, subprocess.SubprocessError):
                pass
        if found[0] == "none" and network_isolation():
            found = ("unshare", network_isolation())
        _ISOLATION[python] = found
    return _ISOLATION[python]


def _limits(memory_mb: int, cpu_seconds: int):
    def apply():
        resource.setrlimit(resource.RLIMIT_AS, (memory_mb << 20, memory_mb << 20))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 5))
        os.setsid()
    return apply


def run_parse(code: Optional[str], values: Sequence[str], seconds: float = CALL_SECONDS, memory_mb: int = MEMORY_MB,
              python: str = None, cpu_seconds: int = 600, isolate: bool = True) -> Dict:
    """
    :param code: the function's code (defines parse)
    :param values: the strings to read, in order
    :param python: the interpreter (default this one), run as `python -I -S`
    :return: {"outcomes": one dict per value (answer, or reason: exception, timeout, not_a_string, crashed, fatal;
        ns), "fatal": the traceback when the code did not even define parse, "first_exception": the traceback of the
        first value that raised, "isolation": bwrap, unshare or none, "network_isolated": bool}
    """
    outcomes: List[Optional[dict]] = [None] * len(values)
    kind, wrapper = isolation(python) if isolate else ("none", [])
    result = {"outcomes": outcomes, "fatal": None, "first_exception": None, "isolation": kind,
              "network_isolated": kind != "none"}
    if not code:
        result["fatal"] = "no code in the reply"
        for i in range(len(values)):
            outcomes[i] = {"reason": "fatal"}
        return result
    cmd = wrapper + [interpreter(python), "-I", "-S", "-c", WORKER]
    spec = json.dumps({"code": code, "seconds": seconds, "blocked": list(BLOCKED_MODULES)}) + "\n"
    start = 0
    while start < len(values):
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             env=SANDBOX_ENV, text=True, preexec_fn=_limits(memory_mb, cpu_seconds))
        sel = selectors.DefaultSelector()
        sel.register(p.stdout, selectors.EVENT_READ)

        def read_line(deadline: float) -> Optional[str]:
            if not sel.select(timeout=max(0.0, deadline - time.monotonic())):
                return None
            return p.stdout.readline()

        try:
            p.stdin.write(spec)
            p.stdin.flush()
            first = read_line(time.monotonic() + 30.0)
            msg = json.loads(first) if first else {"fatal": "the interpreter did not start"}
            if "fatal" in msg:
                result["fatal"] = msg["fatal"]
                for i in range(start, len(values)):
                    outcomes[i] = {"reason": "fatal"}
                return result
            i = start
            while i < len(values):
                p.stdin.write(json.dumps([i, values[i]]) + "\n")
                p.stdin.flush()
                line = read_line(time.monotonic() + seconds + 0.5)
                if not line:                                   # stuck in C past the deadline, or dead
                    crashed = p.poll() is not None
                    outcomes[i] = {"reason": "crashed" if crashed else "timeout", "ns": None}
                    i += 1
                    break
                o = json.loads(line)
                outcomes[o.pop("i")] = o
                if o.get("reason") == "exception" and result["first_exception"] is None:
                    result["first_exception"] = o.get("traceback")
                i += 1
            start = i
        except (BrokenPipeError, ValueError):                 # the interpreter died mid-value
            j = next((n for n in range(start, len(values)) if outcomes[n] is None), len(values))
            if j < len(values):
                outcomes[j] = {"reason": "crashed", "ns": None}
            start = j + 1
        finally:
            sel.close()
            if p.poll() is None:
                p.kill()
            p.wait()
    return result


def accepted(result: Dict) -> bool:
    """the acceptance rule: the code defines parse and no value raised an exception"""
    return result["fatal"] is None and result["first_exception"] is None


def answers(result: Dict) -> List[Optional[str]]:
    """the answer of each value: the returned string, or None (no answer)"""
    return [o.get("answer") if o else None for o in result["outcomes"]]
