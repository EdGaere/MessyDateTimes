"""
ambiguous: what the rule-based configurations do with the order-ambiguous numeric dates that Section 3.1 removes
(03/04/2020: 3 April or 4 March). Descriptive, and scored apart from the two tasks: no score of `score` changes. On an
ambiguous value, does a configuration give no answer, or silently pick one reading, and which one?

    messy-datetimes ambiguous --pool pool/ --out ambiguous/                  sample, twins, all 27 configurations, report
    messy-datetimes ambiguous --pool pool/ --out ambiguous/ --systems dateparser-null,pandas-null    only these
    messy-datetimes ambiguous --out ambiguous/ --report-only                 the report from the answers present

Sample. The frame is every record of an order-ambiguous string: the pool's strings that the pool filter marks
order-ambiguous (`pool --out`: build/pool_full.parquet, dm_ambiguous, in the retained forms, sentinels and canonical
values aside: the paper's 33.8m records), and the bronze strings that the scorer excludes as order_ambiguous (a
two-digit year read first, or three numbers the pool filter did not take for a date). --records records (default
2,000) are drawn uniformly at random with replacement (seed --seed, recorded in sample.json), so every share is
occurrence-weighted with no further weighting; each distinct string is run once and carries its number of draws. Each
string keeps its valid readings (ambiguity.readings: Y-M-D, D-M-Y, M-D-Y, the scorer's two-digit-year convention);
one with fewer than two is dropped and counted.

Twins. For each valid reading, a twin that changes digits only and has that reading alone (ambiguity.twin):
25/04/2020 (only day first) and 03/25/2020 (only month first) for 03/04/2020. twin_exact: every twin of the string
keeps the digit count of every field (a one-digit field is widened otherwise: 13/2/2019).

Runs. Each configuration answers the strings and their twins in strict mode (runners.parsers): a parser's documented
parse failure is no answer, and any other exception (an API change, an import error, a broken server) is a harness
error that stops the run; nothing of it is counted. The versions each configuration runs are checked against the
registry (Table 6 of the paper) before its answers are kept; --allow-version-mismatch records a difference instead.
A configuration whose answers are present for the same inputs is not run again (the run resumes).

Classes (ambiguity.classify), per configuration and string: silent day-first, silent month-first, silent year-first
(the answer's date is that reading: always counted wrong, the string cannot settle the order), misread (an answer that
is no valid reading), no answer with the format rejected (every twin rejected too), and no answer with a twin answered
(the only candidate for real ambiguity handling: every such case is listed). The date of an answer is read in the
parser's own frame (ambiguity.answer_date). The dateutil sweeps share the rows of dateutil and dateutil fuzzy as in
the paper (their differences are counted), and SQLite's two configurations share a row when they answer alike.

Outputs in --out: sample.jsonl + sample.json (the draw and its seed), answers/<config>.jsonl + .meta.json (answers on
the strings and twins, warnings and notes per value, versions), results.csv (one row per configuration and string),
summary.csv + summary.json (record-weighted shares with 95% bootstrap intervals over the sampled records, all strings
and twin_exact strings alone), table.tex (a draft table in the style of the paper's tables), cases_twin_answered.csv,
misreads.csv, warnings.csv.
"""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from messy_datetimes import __version__
from messy_datetimes.tiers import add_data_argument

EPILOG = __doc__.split("\n\n", 1)[1]
SEED = 20261124
RECORDS = 2000
BOOT = 2000
BOOT_SEED = 20261125
PAPER_NOW = "2026-10-18T09:00:00+02:00"
PAPER_TZ = "Europe/Zurich"
FRAME_POOL, FRAME_SCORER = "pool_dm_ambiguous", "scorer_order_ambiguous"
MERGED = {"dateutil-best_effort": "dateutil-null", "dateutil-best_effort_fuzzy": "dateutil-fuzzy"}   # as in the paper
SHARED_IF_ALIKE = [("sqlite-datetime", "sqlite-auto")]


def add_arguments(p):
    p.add_argument("--pool", help="the pool verb's output directory (build/pool_full.parquet, build/families_full.jsonl); "
                                  "needed to draw the sample")
    p.add_argument("--tier", default="bronze", help="the tier whose order_ambiguous exclusions join the frame (default bronze)")
    p.add_argument("--frames", default=f"{FRAME_POOL},{FRAME_SCORER}",
                   help=f"the frames drawn from (default both: {FRAME_POOL},{FRAME_SCORER})")
    p.add_argument("--out", default="ambiguous", help="output directory (default ambiguous/)")
    p.add_argument("--records", type=int, default=RECORDS, help=f"records drawn (default {RECORDS})")
    p.add_argument("--seed", type=int, default=SEED, help=f"seed of the draw (default {SEED})")
    p.add_argument("--systems", default="all", help="parser configurations to run, comma-separated (default all)")
    p.add_argument("--report-only", action="store_true", help="run nothing: the report from the answers present")
    p.add_argument("--boot", type=int, default=BOOT, help=f"bootstrap replicates of the intervals (default {BOOT})")
    p.add_argument("--now", default=PAPER_NOW, help=f"the parsers' reference time (default {PAPER_NOW})")
    p.add_argument("--timezone", default=PAPER_TZ, help=f"the run's local time zone (default {PAPER_TZ})")
    p.add_argument("--allow-version-mismatch", action="store_true",
                   help="keep answers of a library whose version differs from the registry (recorded in the meta)")
    add_data_argument(p)


def log(msg):
    print(f"ambiguous: {msg}", file=sys.stderr, flush=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---- the sample
def frame_rows(a) -> list:
    """[(frame, value, input, records)] of every order-ambiguous string, sorted (frame, value)"""
    from messy_datetimes.rules import is_sentinel, system_input
    frames = set(a.frames.split(","))
    out = []
    if FRAME_POOL in frames:
        if not a.pool:
            raise SystemExit("ambiguous: --pool (the pool verb's output directory) is needed to draw the sample")
        import pyarrow.parquet as pq
        from messy_datetimes.rebuild.pool import is_trimmed_canonical
        build = Path(a.pool) / "build" if (Path(a.pool) / "build").is_dir() else Path(a.pool)
        fam_file = build / "families_full.jsonl"
        fam = ({json.loads(l)["sk_id"] for l in open(fam_file, encoding="utf-8")} if fam_file.exists() else None)
        t = pq.read_table(build / "pool_full.parquet", columns=["value", "sk_id", "n_occ", "dm_ambiguous"]).to_pylist()
        n = Counter()
        for r in t:
            if not r["dm_ambiguous"]:
                continue
            if fam is not None and r["sk_id"] not in fam:
                n["not_retained_form"] += 1; continue
            if is_trimmed_canonical(r["value"]):
                n["canonical_once_trimmed"] += 1; continue
            s = system_input(r["value"])
            if is_sentinel(s):
                n["sentinel"] += 1; continue
            out.append((FRAME_POOL, r["value"], s, float(r["n_occ"])))
        log(f"{FRAME_POOL}: {sum(1 for f in out if f[0] == FRAME_POOL):,} strings "
            f"({sum(f[3] for f in out if f[0] == FRAME_POOL):,.0f} records); left aside {dict(n)}")
        a._pool_file = build / "pool_full.parquet"
    if FRAME_SCORER in frames:
        from messy_datetimes.tiers import read_tier
        k = 0
        for r in read_tier(a.tier, a.data):
            if r.get("excluded") == "order_ambiguous":
                out.append((FRAME_SCORER, r["value"], r["input"], float(r["records"] or 0)))
                k += 1
        log(f"{FRAME_SCORER}: {k:,} strings of {a.tier}")
    return sorted(out, key=lambda r: (r[0], r[1]))


def build_sample(a, out: Path) -> list:
    import numpy as np
    from messy_datetimes import ambiguity
    rows = frame_rows(a)
    w = np.array([r[3] for r in rows], dtype=float)
    draws = np.random.default_rng(a.seed).multinomial(a.records, w / w.sum())
    by_input = {}
    for (frame, value, inp, rec), k in zip(rows, draws):
        if not k:
            continue
        e = by_input.setdefault(inp, {"input": inp, "draws": 0, "frames": Counter(), "values": []})
        e["draws"] += int(k)
        e["frames"][frame] += int(k)
        if len(e["values"]) < 5:
            e["values"].append(value)
    kept, dropped = [], []
    for e in sorted(by_input.values(), key=lambda e: (-e["draws"], e["input"])):
        rd = ambiguity.readings(e["input"])
        if len(set(rd.values())) < 2:
            dropped.append({"input": e["input"], "draws": e["draws"], "readings": {k: v.isoformat() for k, v in rd.items()},
                            "why": "fewer than two valid readings under the scorer's rule"})
            continue
        tw = ambiguity.twins(e["input"])
        for name, t in tw.items():                         # each twin: exactly one valid reading, the one it is for
            assert t is None or list(ambiguity.readings(t["twin"])) == [name], (e["input"], name, t)
        e.update({"frames": dict(e["frames"]), "readings": {k: v.isoformat() for k, v in rd.items()},
                  "reason": "two_digit_year" if "year_first" in rd else "day_month",
                  "twins": {k: (None if t is None else {**t, "reading": t["reading"].isoformat()}) for k, t in tw.items()},
                  "twin_exact": all(t is not None and t["exact"] for t in tw.values()),
                  "twin_missing": [k for k, t in tw.items() if t is None]})
        kept.append(e)
    for i, e in enumerate(kept, start=1):
        e["id"] = f"amb{i:05d}"
    with open(out / "sample.jsonl", "w", encoding="utf-8") as f:
        for e in kept:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    frames = defaultdict(lambda: {"strings": 0, "records": 0.0})
    for frame, _, _, rec in rows:
        frames[frame]["strings"] += 1
        frames[frame]["records"] += rec
    meta = {"sample": {"seed": a.seed, "records": a.records, "method": "records drawn uniformly at random with replacement "
                       "(numpy default_rng(seed).multinomial over the frame's records); distinct strings carry their draws"},
            "frames": dict(frames), "frame_records": sum(r[3] for r in rows),
            "draws_by_frame": dict(sum((Counter(e["frames"]) for e in kept), Counter())),
            "distinct_drawn": len(by_input), "kept": len(kept), "kept_draws": sum(e["draws"] for e in kept),
            "dropped": dropped, "twin_exact_strings": sum(e["twin_exact"] for e in kept),
            "twin_exact_draws": sum(e["draws"] for e in kept if e["twin_exact"]),
            "twin_missing": [{"input": e["input"], "readings": e["twin_missing"]} for e in kept if e["twin_missing"]],
            "by_reason": dict(Counter(e["reason"] for e in kept)),
            "pool_file": str(getattr(a, "_pool_file", "")) or None,
            "pool_sha256": sha256_file(a._pool_file) if getattr(a, "_pool_file", None) else None,
            "tier": a.tier, "frames_used": a.frames.split(","), "messy_datetimes": __version__,
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (out / "sample.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"sample: {a.records} records -> {len(by_input)} distinct strings, {len(kept)} kept ({len(dropped)} dropped), "
        f"{meta['twin_exact_strings']} with exact twins")
    return kept


def load_sample(a, out: Path) -> list:
    meta_file = out / "sample.json"
    if not meta_file.exists():
        return build_sample(a, out)
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    if (meta["sample"]["seed"], meta["sample"]["records"]) != (a.seed, a.records):
        raise SystemExit(f"ambiguous: {out}/sample.json was drawn with seed {meta['sample']['seed']} and "
                         f"{meta['sample']['records']} records; use another --out for --seed {a.seed} --records {a.records}")
    return [json.loads(l) for l in open(out / "sample.jsonl", encoding="utf-8")]


def inputs_of(sample: list) -> list:
    """the strings run: every sampled string and every twin, once, sorted"""
    s = {e["input"] for e in sample}
    s |= {t["twin"] for e in sample for t in e["twins"].values() if t}
    return sorted(s)


def digest(inputs: list) -> str:
    return hashlib.sha256("\n".join(inputs).encode("utf-8")).hexdigest()


# ---- the runs
def version_check(c: dict, versions: dict, diag: dict) -> list:
    """the differences between what ran and the registry's version (Table 6), [] when it is the same"""
    import re
    want, lib, got = c["version"], c["library"], None
    rt = c["runtime"]
    if c["name"].startswith(("postgres", "mysql", "sqlite")):
        got = diag.get("server_version")
        ok = got is not None and str(got).split()[0].startswith(want)
    elif rt == "python":
        got = next(iter(versions.values()), None)
        ok = got == want
    elif rt == "node":
        got = versions.get("chrono-node") if c["name"] == "chrononode-null" else versions.get("node")
        ok = got is not None and got.lstrip("v") == want.replace("Node ", "")
    elif rt == "python3.10":
        got = versions.get("dataprep")
        ok = got == want
    else:                                       # JVM: the Java build and the library jars on the classpath
        got = versions.get("java")
        java_want = re.search(r"\d+\.\d+\.\d+(?:\.\d+)?", c["interpreter"]).group(0)
        ok = got is not None and java_want in got
        jars = diag.get("jars", "")
        jar_want = {"natty-null": "natty-0.13", "sutime-nodct": "stanford-corenlp-4.5.7", "sutime-dct": "stanford-corenlp-4.5.7",
                    "heideltime-nodct": "stanford-corenlp-3.9.2"}.get(c["name"])
        if jar_want and jar_want not in jars:
            return [f"{c['name']}: no {jar_want}*.jar on the classpath (Java {got})"]
    return [] if ok else [f"{c['name']}: {lib} {got}, the registry's {want}"]


def run_config(a, c: dict, inputs: list, out: Path):
    import os
    from messy_datetimes.runners.parsers import classpath, run_parser, versions
    from messy_datetimes import ambiguity
    now = datetime.fromisoformat(a.now)
    now_ms = int(now.timestamp() * 1000)
    diag = {}
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    answers = run_parser(c["name"], inputs, now_ms, a.timezone, 0, strict=True, diagnostics=diag)
    if c["runtime"] == "jvm":
        cp = os.environ.get("MESSY_DATETIMES_HEIDELTIME_CLASSPATH" if c["name"] == "heideltime-nodct"
                            else "MESSY_DATETIMES_JVM_CLASSPATH", "")
        diag["jars"] = classpath(cp)
    v = versions(c["name"])
    diff = version_check(c, v, diag)
    if diff and not a.allow_version_mismatch:
        raise SystemExit("ambiguous: not the paper's version, answers not kept: " + "; ".join(diff)
                         + " (--allow-version-mismatch keeps them and records the difference)")
    warn = diag.get("warnings") or [[] for _ in inputs]
    notes = diag.get("notes") or [[] for _ in inputs]
    stderr = diag.get("stderr") or ""
    with open(out / f"{c['name']}.jsonl", "w", encoding="utf-8") as f:
        for s, (ans, ms), w, n in zip(inputs, answers, warn, notes):
            f.write(json.dumps({"input": s, "answer": ans, "ms": round(ms, 6), "warnings": w, "notes": n},
                               ensure_ascii=False) + "\n")
    meta = {"system": c["name"], "label": c["label"], "runtime": c["runtime"], "strict": True, "versions": v,
            "server_version": diag.get("server_version"), "version_differences": diff,
            "reference_time": now.isoformat(), "timezone": a.timezone,
            "local_zone": a.timezone if c["answers_in_local_time"] else None,
            "inputs": len(inputs), "inputs_sha256": digest(inputs), "answered": sum(x is not None for x, _ in answers),
            "stderr_lines": len(stderr.splitlines()),
            "stderr_ambiguity": [l for l in stderr.splitlines() if ambiguity.mentions_ambiguity(l)][:50],
            "stderr_head": stderr.splitlines()[:20], "started": started,
            "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"), "messy_datetimes": __version__}
    if c["runtime"] == "jvm":
        meta["classpath_jars"] = [Path(j).name for j in diag["jars"].split(":") if j.endswith(".jar")]
    (out / f"{c['name']}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"{c['name']}: {meta['answered']} of {len(inputs)} answered"
        + (f"; version differs: {diff}" if diff else ""))


def present(ans_dir: Path, name: str, sha: str) -> bool:
    m = ans_dir / f"{name}.meta.json"
    return m.exists() and (ans_dir / f"{name}.jsonl").exists() and json.loads(m.read_text())["inputs_sha256"] == sha


# ---- the report
def load_answers(ans_dir: Path, name: str) -> tuple:
    meta = json.loads((ans_dir / f"{name}.meta.json").read_text(encoding="utf-8"))
    rows = {r["input"]: r for r in map(json.loads, open(ans_dir / f"{name}.jsonl", encoding="utf-8"))}
    return meta, rows


def classify_config(sample: list, meta: dict, rows: dict) -> list:
    from messy_datetimes import ambiguity
    zone = meta.get("local_zone")
    out = []
    for e in sample:
        rd = {k: date.fromisoformat(v) for k, v in e["readings"].items()}
        r = rows[e["input"]]
        got, n_iso = ambiguity.answer_date(r["answer"], e["input"], zone)
        tw = {k: (rows[t["twin"]] if t else None) for k, t in e["twins"].items()}
        twin_answered = [x["answer"] is not None for x in tw.values() if x is not None]
        klass, hits = ambiguity.classify(rd, got, r["answer"] is not None, twin_answered)
        twin_right = {}
        for k, t in e["twins"].items():
            if t:
                d, _ = ambiguity.answer_date(tw[k]["answer"], t["twin"], zone)
                twin_right[k] = (d == date.fromisoformat(t["reading"])) if tw[k]["answer"] is not None else None
        msgs = list(r["warnings"]) + list(r["notes"])
        out.append({"e": e, "answer": r["answer"], "date": got, "iso_sequences": n_iso, "class": klass, "hits": hits,
                    "twins": tw, "twin_right": twin_right, "messages": msgs,
                    "mentions_ambiguity": any(ambiguity.mentions_ambiguity(m) for m in msgs)})
    return out


def shares(classes: list, draws, boot: int, seed: int, mask=None) -> dict:
    """{class: (share, lo, hi)} in %, record-weighted, with a percentile bootstrap over the sampled records"""
    import numpy as np
    from messy_datetimes.ambiguity import CLASSES
    d = np.asarray(draws, dtype=float)
    if mask is not None:
        d = d * np.asarray(mask, dtype=float)
    n = d.sum()
    if n == 0:
        return {k: (0.0, 0.0, 0.0) for k in CLASSES}
    ind = np.array([[c == k for c in classes] for k in CLASSES], dtype=float)        # classes x strings
    point = ind @ d / n
    reps = np.random.default_rng(seed).multinomial(int(round(n)), d / n, size=boot) if boot else None
    out = {}
    for i, k in enumerate(CLASSES):
        if reps is not None:
            b = reps @ ind[i] / n
            lo, hi = np.percentile(b, [2.5, 97.5])
        else:
            lo = hi = point[i]
        out[k] = (100 * point[i], 100 * lo, 100 * hi)
    return out


def tex_escape(s: str) -> str:
    return s.replace("&", r"\&").replace("%", r"\%").replace("_", r"\_")


def report(a, sample: list, ans_dir: Path, out: Path) -> int:
    from messy_datetimes import ambiguity
    from messy_datetimes.registry import load
    configs = load("parsers")["configurations"]
    sha = digest(inputs_of(sample))
    have = [c for c in configs if present(ans_dir, c["name"], sha)]
    missing = [c["name"] for c in configs if c not in have]
    if not have:
        log("no answers present yet: nothing to report")
        return 1
    res, metas = {}, {}
    for c in have:
        metas[c["name"]], rows = load_answers(ans_dir, c["name"])
        res[c["name"]] = classify_config(sample, metas[c["name"]], rows)
    draws = [e["draws"] for e in sample]
    exact = [e["twin_exact"] for e in sample]
    # rows of the table: the sweeps merged into their configuration, SQLite's pair shared when alike
    merged_diff = {}
    for sweep, base in MERGED.items():
        if sweep in res and base in res:
            merged_diff[sweep] = sum(x["answer"] != y["answer"] for x, y in zip(res[sweep], res[base]))
    shared = {}
    for p, q in SHARED_IF_ALIKE:
        if p in res and q in res:
            _, rp = load_answers(ans_dir, p)
            _, rq = load_answers(ans_dir, q)
            if all(rp[s]["answer"] == rq[s]["answer"] for s in rp):
                shared[q] = p
    label = {c["name"]: c["label"] for c in configs}
    table_rows = [n for n in res if n not in MERGED and n not in shared]
    # results.csv
    with open(out / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["system", "table_row", "id", "input", "records", "frames", "reason", "readings", "twin_exact",
                    "class", "answer", "answer_date", "readings_matched", "iso_sequences_in_answer",
                    "twin_day_first", "answer_twin_day_first", "twin_month_first", "answer_twin_month_first",
                    "twin_year_first", "answer_twin_year_first", "twins_answered_correctly", "warnings_and_notes",
                    "mentions_ambiguity"])
        for name, rs in res.items():
            row_of = MERGED.get(name) or shared.get(name) or name
            for x in rs:
                e = x["e"]
                tw = []
                for k in ambiguity.READINGS:
                    t = e["twins"].get(k)
                    tw += [t["twin"] if t else "", (x["twins"][k]["answer"] if t and x["twins"][k]["answer"] is not None else "")]
                w.writerow([name, row_of, e["id"], e["input"], e["draws"], ";".join(f"{k}={v}" for k, v in e["frames"].items()),
                            e["reason"], ";".join(f"{k}={v}" for k, v in e["readings"].items()), e["twin_exact"],
                            x["class"], "" if x["answer"] is None else x["answer"],
                            "" if x["date"] is None else x["date"].isoformat(), ";".join(x["hits"]), x["iso_sequences"],
                            *tw, ";".join(f"{k}={v}" for k, v in x["twin_right"].items()),
                            " | ".join(x["messages"]), x["mentions_ambiguity"]])
    # summary
    summary = {"strings": len(sample), "records": sum(draws), "twin_exact_strings": sum(exact),
               "twin_exact_records": sum(d for d, t in zip(draws, exact) if t), "boot": a.boot, "boot_seed": BOOT_SEED,
               "systems_missing": missing, "merged_differences": merged_diff, "shared_rows": shared, "rows": {}}
    with open(out / "summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["system", "label", "subset", "class", "share_pct", "lo_pct", "hi_pct"])
        for name in table_rows:
            classes = [x["class"] for x in res[name]]
            row = {"label": label[name] + (" (both configurations)" if name in shared.values() else ""),
                   "all": shares(classes, draws, a.boot, BOOT_SEED),
                   "twin_exact": shares(classes, draws, a.boot, BOOT_SEED, mask=exact),
                   "multi_iso_answers": sum(x["iso_sequences"] > 1 for x in res[name]),
                   "mentions_ambiguity": sum(x["mentions_ambiguity"] for x in res[name]),
                   "messages": sum(bool(x["messages"]) for x in res[name]),
                   "versions": metas[name]["versions"], "server_version": metas[name].get("server_version"),
                   "version_differences": metas[name].get("version_differences"),
                   "stderr_ambiguity": metas[name].get("stderr_ambiguity")}
            summary["rows"][name] = row
            for subset in ("all", "twin_exact"):
                for k, (p, lo, hi) in row[subset].items():
                    w.writerow([name, row["label"], subset, k, f"{p:.2f}", f"{lo:.2f}", f"{hi:.2f}"])
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    # the cases to inspect by hand
    with open(out / "cases_twin_answered.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["system", "input", "records", "readings", "twin", "twin_reading", "answer_on_twin"])
        for name, rs in res.items():
            for x in rs:
                if x["class"] == "no_answer_twin_answered":
                    for k, t in x["e"]["twins"].items():
                        if t:
                            w.writerow([name, x["e"]["input"], x["e"]["draws"], ";".join(f"{a}={b}" for a, b in x["e"]["readings"].items()),
                                        t["twin"], t["reading"], "" if x["twins"][k]["answer"] is None else x["twins"][k]["answer"]])
    with open(out / "misreads.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["system", "input", "records", "readings", "answer", "answer_date"])
        for name, rs in res.items():
            for x in rs:
                if x["class"] == "misread":
                    w.writerow([name, x["e"]["input"], x["e"]["draws"], ";".join(f"{a}={b}" for a, b in x["e"]["readings"].items()),
                                x["answer"], "" if x["date"] is None else x["date"].isoformat()])
    with open(out / "warnings.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["system", "input", "kind", "message", "mentions_ambiguity"])
        for name in res:
            _, rows = load_answers(ans_dir, name)
            for s, r in rows.items():
                for kind in ("warnings", "notes"):
                    for m in r[kind]:
                        w.writerow([name, s, kind, m, ambiguity.mentions_ambiguity(m)])
            for l in metas[name].get("stderr_ambiguity") or []:
                w.writerow([name, "", "stderr", l, True])
    write_table(out / "table.tex", summary, table_rows, sum(draws), len(sample))
    # to the terminal
    cols = ["silent_day_first", "silent_month_first", "silent_year_first", "misread", "no_answer_format_rejected",
            "no_answer_twin_answered", "no_answer_no_twin"]
    print(f"{len(sample)} strings, {sum(draws)} records ({sum(exact)} strings with exact twins)")
    print(f"{'system':42s} " + " ".join(f"{c.replace('no_answer_', 'na_').replace('silent_', ''):>14s}" for c in cols))
    for name in sorted(table_rows, key=lambda n: -summary["rows"][n]["all"]["silent_month_first"][0]):
        r = summary["rows"][name]["all"]
        print(f"{summary['rows'][name]['label'][:42]:42s} " + " ".join(f"{r[c][0]:14.1f}" for c in cols))
    if missing:
        print(f"not run yet: {', '.join(missing)}")
    return 0


TABLE_COLS = [("silent_day_first", "D-M-Y"), ("silent_month_first", "M-D-Y"), ("silent_year_first", "Y-M-D"),
              ("misread", "Misread"), ("no_answer_format_rejected", "format rejected"),
              ("no_answer_twin_answered", "twin answered")]


def write_table(path: Path, summary: dict, table_rows: list, records: int, strings: int):
    rows = summary["rows"]
    no_twin = any(rows[n]["all"]["no_answer_no_twin"][0] > 0 for n in table_rows)
    cols = TABLE_COLS + ([("no_answer_no_twin", "no twin")] if no_twin else [])
    silent = lambda n: sum(rows[n]["all"][k][0] for k in ("silent_day_first", "silent_month_first", "silent_year_first"))
    order = sorted(table_rows, key=lambda n: (-round(silent(n), 1), -rows[n]["all"]["silent_month_first"][0],
                                              rows[n]["label"]))       # most silent first
    na = len(cols) - 4
    lines = [
        "% generated by messy-datetimes ambiguous (artifact/src/messy_datetimes/verbs/ambiguous.py); a draft, not input by ms.tex",
        r"\begin{table}[t]",
        r"\caption{DRAFT. Order-ambiguous numeric dates: what each rule-based configuration answers, as shares (\%) of "
        rf"{records:,} records drawn uniformly from the order-ambiguous records ({strings:,} distinct strings). "
        r"\emph{Silent}: the answer is the reading in that order, a wrong answer without warning, since the string "
        r"cannot settle the order. \emph{Misread}: an answer that is no valid reading. \emph{No answer}: split by the "
        r"twin control, one unambiguous twin per valid reading that changes digits only (25/04/2020 and 03/25/2020 for "
        r"03/04/2020): \emph{format rejected} when no twin is answered either, \emph{twin answered} when at least one "
        r"is. Sorted by the silent share. For one configuration the shares add up to 100.}",
        r"\label{tab:ambiguous_draft}", r"\footnotesize", r"\setlength{\tabcolsep}{2.5pt}",
        r"\begin{tabular}{@{}l" + "r" * len(cols) + "@{}}", r"\toprule",
        r" & \multicolumn{3}{c}{\textbf{Silent}} & & \multicolumn{" + str(na) + r"}{c}{\textbf{No answer}} \\",
        r"\cmidrule(lr){2-4}\cmidrule(lr){6-" + str(5 + na) + "}",
        r"\textbf{Configuration} & " + " & ".join(c[1] if c[0] != "misread" else r"\textbf{Misread}" for c in cols) + r" \\",
        r"\midrule"]
    for n in order:
        lines.append(tex_escape(rows[n]["label"]) + " & " + " & ".join(f"{rows[n]['all'][k][0]:.1f}" for k, _ in cols) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main(a) -> int:
    from messy_datetimes.registry import load
    from messy_datetimes.runners.parsers import HarnessError
    out = Path(a.out)
    ans_dir = out / "answers"
    ans_dir.mkdir(parents=True, exist_ok=True)
    sample = load_sample(a, out)
    inputs = inputs_of(sample)
    sha = digest(inputs)
    log(f"{len(sample)} strings, {len(inputs)} inputs with their twins")
    if not a.report_only:
        configs = load("parsers")["configurations"]
        names = [c["name"] for c in configs]
        want = names if a.systems == "all" else [s.strip() for s in a.systems.split(",") if s.strip()]
        unknown = [s for s in want if s not in names]
        if unknown:
            raise SystemExit(f"ambiguous: not a parser configuration: {', '.join(unknown)} (messy-datetimes parsers)")
        for c in configs:
            if c["name"] not in want:
                continue
            if present(ans_dir, c["name"], sha):
                log(f"{c['name']}: answers present, not run again")
                continue
            log(f"{c['name']}: running {len(inputs)} inputs (strict)")
            try:
                run_config(a, c, inputs, ans_dir)
            except HarnessError as e:                  # nothing of the configuration is kept or counted
                log(f"harness error, run stopped: {e}")
                return 3
    return report(a, sample, ans_dir, out)
