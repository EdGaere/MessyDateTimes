"""
score: score a system's answers on a tier as the paper does (section 'Scoring').

A tier row is scored unless `excluded` is set; a task's score is sum(score_weight * correct) over its rows (the weights
of a task sum to 1: each family weighs its share of the task's records, and inside a family each sampled form weighs
its records over its inclusion probability, shared by its strings). `correct` is the paper's comparator
(messy_datetimes.comparator); for a string that names a zone abbreviation with more than one UTC offset (CDT, CST, IST,
PST) and no numeric offset, the label's time under any of these offsets is accepted. Also reported, as in the paper: the macro average over families, the score that ignores
zones (a naive answer whose wall clock equals the reference's also counts) and, with --boot, percentile intervals from a
bootstrap that repeats the sample's design inside each family (forms resampled with replacement, each keeping its
strings; seed 20261018, as the paper).

--subsample scores the second-stage subsample of silver (2,413 strings, the prompt comparison of the proprietary models
marked with a dagger in the paper's language-model table): its rows only, each form's weight divided by its second-stage inclusion probability, each family keeping
its silver task. The gold tier's weights are that design restricted to the 1,000 gold strings.

Answers: JSONL, one row per tier row, {"id": the tier row's id, "answer": the system's answer or null}; a row may name
its "system" (one file may hold several), else the system is the file's sidecar <file>.meta.json "system", else the file
name. A meta row {"system": ..., "meta": {...}} or the sidecar may give "local_zone": the zone of a parser that answers
in the machine's local time (the paper's JavaScript parsers and Natty, Europe/Zurich), re-attached to its naive answers
when the reference has an offset, so it is judged on the instant it found. `--answers paper` reads the paper's own
answers on silver (a release file), `--answers paper-subsample` those of the subsample runs. A row that holds an
"error" (a request run could not complete) has no answer, which abstention would count as correct: score refuses it,
as it refuses a missing row, unless --allow-missing.

    messy-datetimes score --tier silver --answers a.jsonl
    messy-datetimes score --tier silver --answers paper --system dateparser-null --boot 2000
    messy-datetimes score --tier silver --subsample --answers paper-subsample --system openai-gpt-5.4-mini__fs1
    messy-datetimes score --tier gold --answers paper --json gold_scores.json
    messy-datetimes score --tier silver --answers paper --main-table --boot 2000     the paper's main results table
    messy-datetimes score --tier COLUMNS --answers paper                             its column table (COLUMNS: the
                                                                                     file `columns` writes)
    messy-datetimes score --tier silver --no-answer --boot 2000

--strings measures the paper's paragraph Strings (section 'Grouping into formats and families') instead of scoring: on any tier, the rows and records
each clause touches (trimming, escapes kept, NFC/NFKC/NFKD, case folding, non-ASCII characters, no further cleaning)
and the distinct strings each declined transformation would merge (on bronze: the pool's distinct values as published
and the distinct strings the systems read, and the strings whose copies were labelled differently); on silver or gold also the share of each task's weight touched, which
bounds the change of any score under that transformation, and with --answers each system's accuracy on the touched
rows (messy_datetimes.strings).

    messy-datetimes score --tier bronze --strings --json strings_bronze.json
    messy-datetimes score --tier silver --strings --answers paper --json strings_silver.json

--no-answer adds the system "no-answer", which returns nothing for every value: the row "No answer" of the paper's
accuracy table, each task's share of NONE labels. With it, --answers may be left out.

A column tier (`columns`; its rows carry column_id) is scored per cell, k and task instead, from answers per (column,
k, held-out string), e.g. those of `infer`: messy_datetimes.column_scores.

    messy-datetimes score --tier columns_seed20261101.jsonl.gz --answers answers_lubridate_columns.jsonl --boot 2000
    messy-datetimes score --tier columns_seed20261101.jsonl.gz --answers transduction/phi-4-mini/answers.jsonl --on prompt
"""
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from importlib import resources
from pathlib import Path
from typing import Dict, List, Optional

from messy_datetimes.comparator import compare
from messy_datetimes.tiers import add_data_argument, fetch, read_jsonl, read_tier

EPILOG = __doc__.split("\n\n", 1)[1]
PAPER_ANSWERS = {"paper": "messy_datetimes_answers_silver.jsonl.gz",
                 "paper-subsample": "messy_datetimes_answers_subsample.jsonl.gz"}
TASKS = ("parsing", "abstention")
NO_ANSWER = "no-answer"
SEED = 20261018
NAIVE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)$")
ZONED = re.compile(r"[+-]\d{2}:\d{2}$|Z$")


def add_arguments(p):
    p.add_argument("--tier", required=True, help="gold, silver, bronze, contamination-original, contamination-rewritten, or a file in the tiers' layout (e.g. from sample)")
    p.add_argument("--answers", action="append",
                   help="an answers file (repeatable), or 'paper' / 'paper-subsample' for the paper's own answers")
    p.add_argument("--no-answer", action="store_true",
                   help="also score the system 'no-answer', which returns nothing for every value (the paper's row No answer)")
    p.add_argument("--strings", action="store_true",
                   help="measure the paper's paragraph Strings (section 'Grouping into formats and families') on the tier: the rows each clause touches, "
                        "the distinct strings each declined normalization merges and, with --answers, the accuracy on "
                        "the touched rows (messy_datetimes.strings)")
    p.add_argument("--show", action="append", default=[], help="with --strings: systems printed one by one")
    p.add_argument("--system", action="append", help="score only these systems (repeatable; default: every system)")
    p.add_argument("--boot", type=int, default=0, help="bootstrap replicates for the intervals (the paper: 2000)")
    p.add_argument("--subsample", action="store_true", help="score silver's second-stage subsample (the proprietary models' prompts)")
    p.add_argument("--outside-subsample", action="store_true",
                   help="score silver's strings outside the second-stage subsample (the language models' rows of the "
                        "paper's main results table)")
    p.add_argument("--main-table", action="store_true",
                   help="the paper's main results table from its own answers (--tier silver --answers paper): the parsers "
                        "on the tier, every language model with its selected prompt outside the subsample, the paper's "
                        "latencies; with --boot, half the width of the 95%% interval")
    p.add_argument("--cluster", choices=["form", "row"], default="form",
                   help="bootstrap unit inside a family: the drawn form (the paper's design) or the row")
    p.add_argument("--allow-missing", action="store_true",
                   help="count a scored row with no answer row, or with a failed request, as no answer")
    p.add_argument("--families", action="store_true", help="also print the score of each family")
    p.add_argument("--classes", action="store_true", help="also print the parsing task's lost records by error class")
    p.add_argument("--json", help="write every score (tasks, families, intervals) to this JSON file")
    p.add_argument("--on", choices=["held_out", "prompt"],
                   help="a column tier: score the held-out strings (default) or each column's first k prompt strings "
                        "(transduction, and an induction function on its k values)")
    p.add_argument("--dump-rows", help="write one JSON line per scored row and system: label, answer, correct, weight")
    add_data_argument(p)


# ---- answers
def load_answers(sources: List[str], data: Optional[str]) -> Dict[str, Dict]:
    """
    {system: {"answers": {id: answer}, "meta": {...}, "errors": {id: error}}} from answers files or the paper's release
    files; errors are the rows of a request that failed (run's "error"), which hold no answer
    """
    out = defaultdict(lambda: {"answers": {}, "meta": {}, "errors": {}})
    for src in sources:
        path = fetch(PAPER_ANSWERS[src], data) if src in PAPER_ANSWERS else Path(src)
        if not path.exists():
            raise SystemExit(f"no answers file {src}: an answers file of run, or paper / paper-subsample for the "
                             "paper's own answers")
        side = Path(str(path) + ".meta.json")
        side_meta = json.loads(side.read_text()) if side.exists() else {}
        default = side_meta.get("system") or re.sub(r"\.jsonl(\.gz)?$", "", path.name)
        for r in read_jsonl(path):
            system = r.get("system") or default
            if "meta" in r:
                out[system]["meta"].update(r["meta"])
                continue
            a = r.get("answer")
            out[system]["answers"][r["id"]] = None if a is None else str(a)
            if r.get("error"):
                out[system]["errors"][r["id"]] = r["error"]
        if side_meta:
            out[default]["meta"] = {**side_meta, **out[default]["meta"]}
    return dict(out)


def prepare(answer: Optional[str], label: str, local_zone: Optional[str]) -> Optional[str]:
    """the answer as the comparator sees it: a local-time parser's naive answer gets its zone when the label has one"""
    if answer is None or not local_zone or label == "NONE" or not ZONED.search(label):
        return answer
    m = NAIVE.match(answer.strip())
    if not m:
        return answer
    from zoneinfo import ZoneInfo
    return datetime.fromisoformat(m.group(1)).replace(tzinfo=ZoneInfo(local_zone)).isoformat()


def correct(label: str, answer: Optional[str], ignore_zone: bool = False) -> bool:
    """the comparator's verdict; ignore_zone also accepts a naive answer with the reference's wall clock"""
    ok = compare(label, answer)
    if not ok and ignore_zone and label != "NONE" and answer is not None:
        ok = compare(re.sub(r"([+-]\d{2}:\d{2})$", "", label), re.sub(r"(Z|[+-]\d{2}:?\d{2})$", "", answer.strip()))
    return ok


def _zone_rule():
    """the abbreviations with more than one UTC offset (data/zone_abbrev.json: the IANA database, 2024) and the patterns"""
    global _ZONE
    if _ZONE is None:
        amb = json.loads(resources.files("messy_datetimes").joinpath("data", "zone_abbrev.json").read_text())["ambiguous"]
        name = re.compile(r"(?<![A-Za-z])(?:[AP]M)?(" + "|".join(sorted(amb, key=len, reverse=True)) + r")(?![A-Za-z])")
        # a numeric offset: after a clock time (and AM/PM), after GMT or UTC, or at the end of the string
        numeric = re.compile(r"(?:\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?\s*(?:[AaPp]\.?[Mm]\.?)?\s*|GMT\s*|UTC\s*)[+-]\d{1,2}(?::?\d{2})?(?!\d)"
                             r"|[+-]\d{2}:?\d{2}\)?\s*$|\d{2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?Z")
        _ZONE = (amb, name, numeric)
    return _ZONE


_ZONE = None


def zone_alternatives(value: str, label: str) -> tuple:
    """
    A zone abbreviation with more than one UTC offset (CST: -06:00, -05:00, +08:00) does not fix the instant: for a
    string that names one and writes no numeric offset, the label's wall-clock time with any of the abbreviation's
    offsets is accepted (the paper, section 'Scoring').

    :param value: the string as a system reads it (a tier row's input)
    :param label: the row's label
    :return: the label under each other offset of the abbreviation, () when the rule does not apply
    """
    m = re.search(r"^(.*T\d{2}:\d{2}.*?)([+-]\d{2}:\d{2})$", label) if label != "NONE" else None
    if not m:
        return ()
    amb, name, numeric = _zone_rule()
    z = name.search(value)
    if not z or numeric.search(name.sub(" ", value)):
        return ()
    return tuple(m.group(1) + o for o in amb[z.group(1)] if o != m.group(2))


CLASSES = ("answered NONE", "no answer", "day/month swap", "wrong year", "other date", "time invented", "time lost",
           "zone lost", "zone wrong")
ISO_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?(?:[.,]\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?")


def _fields(s: str):
    """(year, month, day, time or None, zone or None) of the first ISO 8601 date in s, or None"""
    m = ISO_DATE.search(s)
    if not m:
        return None
    y, mo, d, h, mi, sec, z = m.groups()
    return y, f"{int(mo):02d}", f"{int(d):02d}", None if h is None else f"{int(h):02d}:{mi}:{sec or '00'}", z


def error_class(label: str, answer: Optional[str]) -> str:
    """
    The error class of a wrong answer, the first that applies (the paper, section 'Scoring'): a datetime answered to a NONE
    label; no answer (nothing, or no ISO 8601 date in it); day and month swapped; wrong year; another date; a time
    invented for a date alone; a time lost or wrong; a zone lost; a zone wrong.

    :param label: the row's label
    :param answer: the system's answer after prepare(), known to be wrong
    :return: one of CLASSES
    """
    if label == "NONE":
        return "answered NONE"
    q = _fields(answer) if answer is not None else None
    if q is None:
        return "no answer"
    t = _fields(label)
    if t is None:
        return "other date"
    (ty, tm, td, tt, tz), (qy, qm, qd, qt, qz) = t, q
    if (qy, qm, qd) == (ty, td, tm) and tm != td:
        return "day/month swap"
    if (qm, qd) == (tm, td) and qy != ty:
        return "wrong year"
    if (qy, qm, qd) != (ty, tm, td):
        return "other date"
    if (qt or "00:00:00") != (tt or "00:00:00"):
        return "time invented" if tt is None else "time lost"
    return "zone lost" if tz and not qz else "zone wrong"


def task_share() -> Dict[str, float]:
    """each task's share of the pool's records (data/task_share.json), the weights of the score over both tasks"""
    d = json.loads(resources.files("messy_datetimes").joinpath("data", "task_share.json").read_text())
    return {t: d[t] for t in TASKS}


# ---- the design
def subsample_design():
    """the second-stage subsample of silver: {"sub_rows": [sample_row_id], "sub_pi2": {pattern_id: probability}}"""
    return json.loads(resources.files("messy_datetimes").joinpath("data", "subsample.json").read_text())


def design(rows: List[dict], subsample: bool, outside: bool = False):
    """
    :param rows: the tier's rows in sample order
    :param subsample: restrict silver to its second-stage subsample
    :param outside: restrict silver to the strings outside its second-stage subsample (the paper's rows of the language
        models, whose prompt is chosen on the subsample): a form keeps its weight, shared by its strings outside; a
        family is renormalised over the forms it keeps
    :return: (scored rows, {row id: weight}, bootstrap groups {family: [rows]}): the scored rows and their weights
        (each task's sum to 1), and the rows the paper's bootstrap draws from (scored rows and the canonical ISO
        controls, which consume the generator's draws as in the paper's run)
    """
    in_design = [r for r in rows if r["excluded"] in (None, "clean_iso")]
    if subsample or outside:
        sub = subsample_design()
        inside, pi2 = set(sub["sub_rows"]), sub["sub_pi2"]
        keep = {r["sample_row_id"] for r in in_design if (r["sample_row_id"] in inside) != outside}
        per_form = defaultdict(int)                          # a form's strings in the design, before and after
        for r in in_design:
            per_form[r["pattern_id"]] += 1
        in_design = [r for r in in_design if r["sample_row_id"] in keep]
        per_form_sub = defaultdict(int)
        for r in in_design:
            per_form_sub[r["pattern_id"]] += 1
        scored = [r for r in in_design if r["excluded"] is None]
        # inside a family a silver weight is proportional to the form's records / (pi * strings of the form); the
        # subsample divides by pi2 and shares the form's weight among its subsample strings
        sw = {r["_k"]: r["score_weight"] * per_form[r["pattern_id"]] / per_form_sub[r["pattern_id"]] / (1 if outside else pi2[str(r["pattern_id"])])
              for r in scored}
        family_w, family_sw = defaultdict(float), defaultdict(float)
        full_family_w = defaultdict(float)
        for r in rows:
            if r["excluded"] is None and r["score_weight"] is not None:
                full_family_w[r["family"]] += r["score_weight"]      # the family's share of its task (records)
        for r in scored:
            family_sw[r["family"]] += sw[r["_k"]]
        task_w = defaultdict(float)
        for f in {r["family"] for r in scored}:
            task_w[next(r["task"] for r in scored if r["family"] == f)] += full_family_w[f]
        weight = {r["_k"]: full_family_w[r["family"]] / task_w[r["task"]] * sw[r["_k"]] / family_sw[r["family"]]
                  for r in scored}
    else:
        scored = [r for r in in_design if r["excluded"] is None and r.get("score_weight") is not None]
        weight = {r["_k"]: r["score_weight"] for r in scored}
    groups = defaultdict(list)
    for r in in_design:
        groups[r["family"]].append(r)
    return scored, weight, groups


def score(rows: List[dict], systems: Dict[str, Dict], boot: int = 0, subsample: bool = False, cluster: str = "form",
          allow_missing: bool = False, dump=None, outside: bool = False) -> Dict:
    """
    :param rows: the tier's rows
    :param systems: load_answers()
    :return: {"systems", "tasks": {task: {system: {weighted, macro, weighted_nozone, [weighted_ci, macro_ci]}}},
        "both": {system: {weighted, [weighted_ci]}} (both tasks together, each at its share of the pool's records;
        when the tier holds both), "classes": {system: {error class: share of the parsing task's records lost}},
        "families": {family: {task, n, weight, acc: {system: ...}}}, "boot", "next"}
    """
    import numpy as np
    rows = sorted(rows, key=lambda r: r.get("sample_row_id") or 0)
    for k, r in enumerate(rows):
        r["_k"] = k                       # a row's key: a sample by property can hold the same string (id) twice
    scored, weight, groups = design(rows, subsample, outside)
    names = sorted(systems)
    ok, oknz = {}, {}
    classes = {s: dict.fromkeys(CLASSES, 0.0) for s in names}
    for s in names:
        answers, zone = systems[s]["answers"], systems[s]["meta"].get("local_zone")
        missing = [r["id"] for r in scored if r["id"] not in answers]
        if missing and not allow_missing:
            raise SystemExit(f"{s}: no answer for {len(missing)} of {len(scored)} scored rows (e.g. {missing[0]}); "
                             "pass --allow-missing to count them as no answer")
        # a failed request is no answer, which abstention would count as correct: refused like a missing row
        errors = systems[s].get("errors") or {}
        failed = [r["id"] for r in scored if r["id"] in errors]
        if failed and not allow_missing:
            raise SystemExit(f"{s}: {len(failed)} of {len(scored)} scored rows hold a failed request, not an answer "
                             f"(first: {errors[failed[0]]}); run the same run command again to retry them, or pass "
                             "--allow-missing to count them as no answer")
        ok[s], oknz[s] = {}, {}
        for r in scored:
            a = prepare(answers.get(r["id"]), r["label"], zone)
            ok[s][r["_k"]] = correct(r["label"], a)
            if not ok[s][r["_k"]] and a is not None:    # an ambiguous zone abbreviation: any of its offsets
                ok[s][r["_k"]] = any(correct(t, prepare(answers.get(r["id"]), t, zone))
                                     for t in zone_alternatives(r["input"], r["label"]))
            oknz[s][r["_k"]] = ok[s][r["_k"]] or correct(r["label"], a, ignore_zone=True)
            if not ok[s][r["_k"]] and r["task"] == "parsing":
                classes[s][error_class(r["label"], a)] += weight[r["_k"]]
            if dump:
                dump.write(json.dumps({"system": s, "id": r["id"], "input": r["input"], "label": r["label"],
                                       "answer": answers.get(r["id"]), "correct": ok[s][r["_k"]], "task": r["task"],
                                       "family": r["family"], "weight": weight[r["_k"]]}, ensure_ascii=False) + "\n")
    fam = defaultdict(list)
    for r in scored:
        fam[r["family"]].append(r)
    wmean = lambda v, ids: sum(weight[i] * v[i] for i in ids) / sum(weight[i] for i in ids)
    families = {}
    for f, rs in fam.items():
        ids = [r["_k"] for r in rs]
        families[f] = {"task": rs[0]["task"], "n": len(rs), "weight": sum(weight[i] for i in ids),
                       "example": rs[0]["input"], "acc": {s: wmean(ok[s], ids) for s in names},
                       "acc_nozone": {s: wmean(oknz[s], ids) for s in names}}
    tasks = {}
    for t in TASKS:
        fs = [f for f, v in families.items() if v["task"] == t]
        if not fs:
            continue
        tw = sum(families[f]["weight"] for f in fs)
        tasks[t] = {s: {"weighted": sum(families[f]["acc"][s] * families[f]["weight"] for f in fs) / tw,
                        "macro": sum(families[f]["acc"][s] for f in fs) / len(fs),
                        "weighted_nozone": sum(families[f]["acc_nozone"][s] * families[f]["weight"] for f in fs) / tw}
                    for s in names}
    result = {"systems": names, "subsample": subsample, "outside_subsample": outside, "rows_scored": len(scored), "tasks": tasks, "families": families,
              "classes": classes, "boot": None}
    share = task_share()
    if all(t in tasks for t in TASKS):
        result["both"] = {s: {"weighted": sum(share[t] * tasks[t][s]["weighted"] for t in TASKS)} for s in names}
    by_task_reps = {}
    if boot:
        rng = np.random.default_rng(SEED)
        sw = {r["_k"]: weight.get(r["_k"], 0.0) for g in groups.values() for r in g}
        reps = {}
        for g in sorted(groups):
            rs = groups[g]
            if cluster == "row":
                units = [[j] for j in range(len(rs))]
            else:
                by = defaultdict(list)
                for j, r in enumerate(rs):
                    by[r["pattern_id"]].append(j)
                units = list(by.values())
            pick = rng.integers(0, len(units), size=(boot, len(units)))
            if g not in families:                             # the canonical ISO controls: drawn, never scored
                continue
            M = np.array([[ok[s][r["_k"]] if r["excluded"] is None else 0 for s in names] for r in rs], dtype=float)
            w = np.array([sw[r["_k"]] for r in rs])
            S = np.array([(M[u] * w[u][:, None]).sum(0) for u in units])
            n = np.array([w[u].sum() for u in units])
            reps[g] = S[pick].sum(1) / n[pick].sum(1)[:, None]
        ci = lambda x: [float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))]
        for g in reps:
            families[g]["ci"] = {s: ci(reps[g][:, k]) for k, s in enumerate(names)}
        result["boot"] = {"B": boot, "cluster": cluster, "seed": SEED}
        for t in tasks:
            fs = [g for g in sorted(groups) if g in families and families[g]["task"] == t]
            fw = np.array([families[g]["weight"] for g in fs], dtype=float)
            fw /= fw.sum()
            W = sum(reps[g] * x for g, x in zip(fs, fw))
            by_task_reps[t] = W
            Mc = sum(reps[g] for g in fs) / len(fs)
            for k, s in enumerate(names):
                tasks[t][s]["weighted_ci"] = ci(W[:, k])
                tasks[t][s]["macro_ci"] = ci(Mc[:, k])
            rank = sorted(range(len(names)), key=lambda k: -tasks[t][names[k]]["weighted"])
            tasks[t]["_next"] = [{"a": names[a], "b": names[b], "diff": float(W[:, a].mean() - W[:, b].mean()),
                                  "ci": ci(W[:, a] - W[:, b]), "p_a_beats_b": float((W[:, a] > W[:, b]).mean())}
                                 for a, b in zip(rank, rank[1:])]
        if "both" in result:
            both = sum(share[t] * by_task_reps[t] for t in TASKS)
            for k, s in enumerate(names):
                result["both"][s]["weighted_ci"] = ci(both[:, k])
    return result


def paper_timing() -> Dict:
    """the paper's latencies (timings/, run_2026-11-11 and the later runs): {"ms": {system: mean ms per value},
    "cascade": the ratios and costs the cascade table composes} (data/paper_timing.json, tools/make_paper_timing.py)"""
    return json.loads(resources.files("messy_datetimes").joinpath("data", "paper_timing.json").read_text())


def main_rows() -> List[Dict]:
    """the rows of the paper's main results table: {system (its answers), label, outside}"""
    from messy_datetimes.registry import load
    out = [{"system": c["name"], "label": c["label"], "outside": False} for c in load("parsers")["configurations"]]
    for m in load("models")["models"].values():
        for r in m.get("paper_rows", []):
            key = m["paper_key"] + ("_nothink" if r["reasoning"] == "off" else "") + "__" + r["prompt"]
            proprietary = m["kind"] == "proprietary"
            two = len(m["paper_rows"]) > 1 or r["reasoning"] == "off"
            out.append({"system": key + ("_full" if proprietary else ""), "outside": True,
                        "label": m["name"] + (", API" if proprietary else f", thinking {r['reasoning']}" if two else "")})
    return out + [{"system": NO_ANSWER, "label": "No answer", "outside": False}]


def main_table(rows: List[dict], systems: Dict[str, Dict], boot: int = 0) -> List[Dict]:
    """the paper's main results table, best first: [{system, label, both, [ci], parsing, abstention, ms}]"""
    ms = paper_timing()["ms"]
    systems = {**systems, NO_ANSWER: {"answers": {r["id"]: None for r in rows}, "meta": {}, "errors": {}}}
    out = []
    for outside in (False, True):
        wanted = [r for r in main_rows() if r["outside"] == outside]
        missing = [r["system"] for r in wanted if r["system"] not in systems]
        if missing:
            raise SystemExit(f"the answers hold no {missing}")
        res = score(rows, {r["system"]: systems[r["system"]] for r in wanted}, boot, outside=outside)
        for r in wanted:
            b = res["both"][r["system"]]
            out.append({"system": r["system"], "label": r["label"], "both": b["weighted"], "both_ci": b.get("weighted_ci"),
                        **{t: res["tasks"][t][r["system"]]["weighted"] for t in TASKS}, "ms": ms.get(r["system"])})
    return sorted(out, key=lambda r: -r["both"])


def report_main_table(table: List[Dict], out=sys.stdout):
    width = max(len(r["label"]) for r in table)
    print(f"{'configuration':{width}s} {'both':>6s} {'+/-':>4s} {'parsing':>8s} {'abst.':>6s} {'ms':>8s}", file=out)
    for r in table:
        ci, m = r["both_ci"], r["ms"]
        half = f"{50 * (ci[1] - ci[0]):4.1f}" if ci else "    "
        lat = "--" if m is None else f"{m:.3f}" if m < 0.01 else f"{m:.2f}" if m < 1 else f"{m:.1f}" if m < 10 else f"{m:,.0f}"
        print(f"{r['label']:{width}s} {100 * r['both']:6.1f} {half} {100 * r['parsing']:8.1f} {100 * r['abstention']:6.1f} "
              f"{lat:>8s}", file=out)


def report(result: Dict, show_families: bool, out=sys.stdout, show_classes: bool = False):
    names = result["systems"]
    width = max([len("system")] + [len(s) for s in names])         # the system column: every name whole
    print(f"{result['rows_scored']} rows scored{' (second-stage subsample)' if result['subsample'] else ' (outside the second-stage subsample)' if result.get('outside_subsample') else ''}, "
          f"{len(result['families'])} families, {len(names)} systems", file=out)
    for t, by in result["tasks"].items():
        share = sum(v["weight"] for v in result["families"].values() if v["task"] == t)
        n_fam = sum(v["task"] == t for v in result["families"].values())
        print(f"\n{t.upper()}: {n_fam} families", file=out)
        print(f"{'system':{width}s} {'weighted':>8s} {'95% CI':>13s} {'macro':>6s} {'no-zone':>8s}", file=out)
        for s in sorted(names, key=lambda s: -by[s]["weighted"]):
            x = by[s]
            c = x.get("weighted_ci")
            print(f"{s:{width}s} {100 * x['weighted']:8.1f} " + (f"[{100 * c[0]:5.1f},{100 * c[1]:5.1f}]" if c else " " * 13)
                  + f" {100 * x['macro']:6.1f} {100 * x['weighted_nozone']:8.1f}", file=out)
    if "both" in result:
        share = task_share()
        print("\nBOTH TASKS: " + ", ".join(f"{t} {100 * share[t]:.1f}%" for t in TASKS) + " of the pool's records", file=out)
        print(f"{'system':{width}s} {'weighted':>8s} {'95% CI':>13s}", file=out)
        for s in sorted(names, key=lambda s: -result["both"][s]["weighted"]):
            x = result["both"][s]
            c = x.get("weighted_ci")
            print(f"{s:{width}s} {100 * x['weighted']:8.1f} " + (f"[{100 * c[0]:5.1f},{100 * c[1]:5.1f}]" if c else ""), file=out)
    if show_classes and "parsing" in result["tasks"]:
        print("\nPARSING, records lost by error class (% of the task's records)", file=out)
        print(f"{'system':{width}s} " + " ".join(f"{c.replace('answered NONE', 'NONE answ.').replace('day/month swap', 'd/m swap')[:10]:>10s}" for c in CLASSES), file=out)
        for s in sorted(names, key=lambda s: -result["tasks"]["parsing"][s]["weighted"]):
            print(f"{s:{width}s} " + " ".join(f"{100 * result['classes'][s][c]:10.2f}" for c in CLASSES), file=out)
    if show_families:
        print(f"\n{'family':52s} {'task':10s} {'n':>4s} " + " ".join(f"{s[:10]:>10s}" for s in names), file=out)
        for f, v in sorted(result["families"].items(), key=lambda kv: -kv[1]["weight"]):
            print(f"{f[:52]:52s} {v['task']:10s} {v['n']:4d} " + " ".join(f"{100 * v['acc'][s]:10.1f}" for s in names), file=out)


def main(a) -> int:
    if not a.answers and not a.no_answer and not a.strings:
        raise SystemExit("score needs --answers (an answers file, paper or paper-subsample), --no-answer or --strings")
    rows = list(read_tier(a.tier, a.data))
    if rows and "column_id" in rows[0]:                 # the column tier: per cell, k and task
        if a.no_answer or not a.answers:
            raise SystemExit("--no-answer scores the gold, silver or bronze tier, not a column tier")
        from messy_datetimes import column_scores
        return column_scores.main(a, rows)
    if a.subsample and a.outside_subsample:
        raise SystemExit("--subsample and --outside-subsample exclude each other")
    if a.outside_subsample and a.tier != "silver":
        raise SystemExit("--outside-subsample scores the silver tier")
    if a.main_table:
        if a.tier != "silver" or a.answers != ["paper"]:
            raise SystemExit("--main-table needs --tier silver --answers paper")
        table = main_table(rows, load_answers(a.answers, a.data), a.boot)
        report_main_table(table)
        if a.json:
            with open(a.json, "w", encoding="utf-8") as f:
                json.dump(table, f, ensure_ascii=False, indent=1)
        return 0
    systems = load_answers(a.answers or [], a.data)
    if a.system:
        unknown = [s for s in a.system if s not in systems]
        if unknown:
            raise SystemExit(f"no answers for {unknown}; the answers hold {len(systems)} systems, e.g. {sorted(systems)[:5]}")
        systems = {s: systems[s] for s in a.system}
    if a.strings:                                       # the paragraph Strings: counts, weights, accuracy
        from messy_datetimes import strings
        res = {"tier": a.tier, "counts": strings.counts(rows)}
        if any(r.get("score_weight") is not None for r in rows):
            res["scored"] = strings.scored(rows, systems, a.allow_missing)
        strings.report(res, a.show)
        if a.json:
            with open(a.json, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        return 0
    if a.no_answer:                                     # a system that returns nothing for every value of the tier
        systems[NO_ANSWER] = {"answers": {r["id"]: None for r in rows}, "meta": {}, "errors": {}}
    dump = open(a.dump_rows, "w", encoding="utf-8") if a.dump_rows else None
    result = score(rows, systems, a.boot, a.subsample, a.cluster, a.allow_missing, dump, a.outside_subsample)
    if dump:
        dump.close()
    report(result, a.families, show_classes=a.classes)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    return 0
