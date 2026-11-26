"""
run: run a system over a tier, one value at a time, timing each value; the answers are what `score` reads.

    messy-datetimes run --system dateparser --tier silver                  the default configuration of a library
    messy-datetimes run --system dateutil-fuzzy --tier gold --limit 100
    messy-datetimes run --system phi-4-mini --tier silver --prompt direct2 --base-url http://localhost:8000/v1
    messy-datetimes run --system claude-haiku-5.5 --tier silver --prompt direct1     (ANTHROPIC_API_KEY)
    messy-datetimes run --system induction:functions/<model> --tier columns_seed20261101.jsonl.gz --workers 12

induction:<dir> runs the parsers a language model wrote (`generate`, one model's output directory) over a column tier:
each function reads its k values and its column's held-out strings in the sandbox (messy_datetimes.induction_run).

Every row of the tier is run, the excluded ones too (score drops them). The answers file holds one line per row,
{"id", "system", "answer", "ms"}: the tier row's id, the system's answer (null for none) and that value's latency in
milliseconds, measured inside the parser's runtime (Python, Node, JVM) around the one call. Beside it,
<out>.meta.json records the system, its settings and versions, the tier, the reference time, the time zone and the
machine; for the parsers that answer in local time it holds local_zone, which score re-attaches.

A language model's endpoint is probed before the pass: one that cannot be reached, or that refuses the request, stops
the run before it writes a row. A request that still fails after its retries leaves its row without an answer and
with the error; run then exits 1, score refuses such rows, and the same command again retries them (the run resumes).

The parsers resolve partial and relative values against a reference time: --now, by default the paper's
(2026-10-18T09:00:00+02:00), with the machine's local zone --timezone (default Europe/Zurich, the paper's), so the
defaults reproduce the paper's answers. --now clock uses the clock instead.
"""
import json
import os
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from messy_datetimes import __version__
from messy_datetimes.tiers import add_data_argument, read_tier, tier_path, TIERS

EPILOG = __doc__.split("\n\n", 1)[1]
PAPER_NOW = "2026-10-18T09:00:00+02:00"           # 1792306800000 ms, the fixed reference time of the paper's runs
PAPER_TZ = "Europe/Zurich"


def _llm():
    try:
        from messy_datetimes.runners import llm
        return llm
    except ImportError:
        return None


def add_arguments(p):
    p.add_argument("--system", required=True,
                   help="a parser configuration or library (messy-datetimes parsers), or a language model (messy-datetimes models)")
    p.add_argument("--tier", default="silver", help="gold, silver, bronze, contamination-original, contamination-rewritten, or a file in the tiers' layout (default silver)")
    p.add_argument("--prompt", help="language models: the prompt (messy-datetimes prompts)")
    p.add_argument("--base-url", help="language models: an OpenAI-compatible endpoint (vLLM: http://host:8000/v1)")
    p.add_argument("--out", help="the answers file (default answers_<system>_<tier>.jsonl)")
    p.add_argument("--limit", type=int, help="run only the first N rows of the tier")
    p.add_argument("--now", default=PAPER_NOW, help=f"parsers: the reference time, ISO 8601 with an offset, or 'clock' (default {PAPER_NOW})")
    p.add_argument("--timezone", default=PAPER_TZ, help=f"parsers: the run's local time zone, IANA (default {PAPER_TZ})")
    p.add_argument("--warmup", type=int, default=0, help="parsers: run the first N values once, untimed, before the timed pass")
    p.add_argument("--workers", type=int, default=1, help="induction: functions run at a time (default 1)")
    p.add_argument("--python", help="induction: the interpreter the functions run in (default this one, as python -I -S)")
    add_data_argument(p)
    llm = _llm()
    if llm is not None and hasattr(llm, "add_arguments"):
        llm.add_arguments(p.add_argument_group("language models"))


def machine() -> dict:
    cpu = None
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        cpu = platform.processor() or None
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
    return {"host": platform.node(), "cpu": cpu, "logical_cpus": cpus, "platform": platform.platform(),
            "python": platform.python_version()}


def parser_config(name: str):
    """the registry entry of a parser configuration or library, None when the name is no parser"""
    from messy_datetimes.registry import load
    r = load("parsers")
    key = name.strip().lower()
    key = r["defaults"].get(key, key)
    return next((c for c in r["configurations"] if c["name"] == key), None)


def unknown_system(name: str, backends) -> str:
    """the message for a --system that is neither a parser nor a language model, with the names closest to it"""
    from difflib import get_close_matches
    from messy_datetimes.registry import load
    parsers, models = load("parsers"), list(load("models")["models"])
    configurations = [c["name"] for c in parsers["configurations"]]
    near = get_close_matches(name.strip().lower(), configurations + list(parsers["defaults"]) + models, n=3)
    return (f"unknown system '{name}'" + (f" (did you mean {' or '.join(near)}?)" if near else "")
            + f": not a parser configuration or library (messy-datetimes parsers: {', '.join(configurations)}), nor "
              f"a language model (messy-datetimes models: {', '.join(models)}; or <backend>:<model> with backend "
              f"{', '.join(backends)})")


def default_out(system: str, tier: str) -> Path:
    t = tier if tier in TIERS else Path(tier).name.split(".")[0]
    return Path(f"answers_{system}_{t}.jsonl")


def run_parser(a, c, rows, out: Path) -> dict:
    from messy_datetimes.runners.parsers import run_parser as run, versions
    if a.now == "clock":
        now_ms, now_iso = None, None
    else:
        now = datetime.fromisoformat(a.now)
        if now.tzinfo is None:
            raise SystemExit("--now needs an offset (2026-10-18T09:00:00+02:00) or 'clock'")
        now_ms, now_iso = int(now.timestamp() * 1000), now.isoformat()
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    answers = run(c["name"], [r["input"] for r in rows], now_ms, a.timezone, a.warmup)
    with open(out, "w", encoding="utf-8") as f:
        for r, (ans, ms) in zip(rows, answers):
            f.write(json.dumps({"id": r["id"], "system": c["name"], "answer": ans, "ms": round(ms, 6)}, ensure_ascii=False) + "\n")
    meta = {"system": c["name"], "kind": "parser", "label": c["label"], "runtime": c["runtime"],
            "settings": {"call": c["call"], "options": c["options"], "reference_time": now_iso,
                         "reference_time_ms": now_ms, "warmup": a.warmup},
            "timezone": a.timezone, "versions": versions(c["name"]), "started": started,
            "median_ms": median(ms for _, ms in answers) if answers else None,
            "answered": sum(ans is not None for ans, _ in answers)}
    if c["answers_in_local_time"]:
        meta["local_zone"] = a.timezone
    return meta


def main(a) -> int:
    if a.system.startswith("induction:"):                 # the parsers a language model wrote, over a column tier
        from messy_datetimes import induction_run
        return induction_run.main(a)
    path = tier_path(a.tier, a.data)
    rows = []
    for r in read_tier(a.tier, a.data):
        rows.append(r)
        if a.limit and len(rows) >= a.limit:
            break
    c = parser_config(a.system)
    name = c["name"] if c else a.system
    out = Path(a.out) if a.out else default_out(name, a.tier)
    out.parent.mkdir(parents=True, exist_ok=True)
    if c is not None:
        if a.prompt or a.base_url:
            raise SystemExit(f"{name} is a parser: --prompt and --base-url are for language models")
        meta = run_parser(a, c, rows, out)
    else:
        llm = _llm()
        if llm is None:
            raise SystemExit(f"'{a.system}' is no parser configuration (messy-datetimes parsers), and the language-model "
                             "runner (messy_datetimes.runners.llm) is not installed")
        if not llm.is_model_system(a.system):
            raise SystemExit(unknown_system(a.system, llm.BACKENDS))
        meta = dict(llm.run(a, rows, out) or {})
        meta.setdefault("system", a.system)
        meta.setdefault("kind", "model")
    meta = {**meta, "tier": a.tier, "tier_file": str(path), "rows": len(rows), "answers": str(out),
            "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"), "machine": machine(),
            "messy_datetimes": __version__}
    Path(str(out) + ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)} rows -> {out} (median {meta.get('median_ms') or 0:.3f} ms per value)", file=sys.stderr)
    if meta.get("errors"):
        print(f"{meta['errors']} of {len(rows)} rows failed after their retries (first: {meta.get('first_error')}); "
              "score refuses them: run the same command again to retry them", file=sys.stderr)
        return 1
    return 0
