"""
sample: draw a stratified sample of the benchmark, weighted as the paper weighs silver (Sections 3.1 and 4.4).

    messy-datetimes sample                             the paper's draw: redraws silver, 10,760 strings, with its weights
    messy-datetimes sample --check                     the same, compared with the silver tier string by string
    messy-datetimes sample --by language --seed 7      up to 40 forms per language, 3 strings per form, fresh uniforms
    messy-datetimes sample --by zone --per-stratum 20  strata by the label's UTC offset (naive, NONE, +01:00, ...)
    messy-datetimes score --tier sample_language_seed7.jsonl.gz --answers answers.jsonl

A stratum is a family (the paper), a language (the page's language tag), a schema.org property (a form's records split
across properties in proportion to the scan's counts) or a zone (the label's offset). Up to --per-stratum forms of a
stratum are drawn on their records, then 3 strings per form on theirs (Efraimidis-Spirakis, with uniforms fixed per
unit: the hash of the unit, and of the seed when it is not the paper's). The defaults (by family, seed 20261018) are the
paper's draw, which also keeps what the first release drew: the result is the silver tier, rows, order and weights.

The output has the tiers' layout, one row per drawn string, with sample_row_id, task and score_weight (a task's weights
sum to 1, so a system's score on a task is the weighted sum of its correct strings: the score verb). A draw other than
the paper's carries bronze labels, omits the canonical ISO control stratum (out of scope, its strings are not shipped),
and adds the field stratum unless the strata are families; by property a string can be drawn under several properties.
Strings that leave the benchmark at scoring (excluded) are drawn and carry no weight.
"""
import gzip
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

EPILOG = __doc__.split("\n\n", 1)[1]
FORMS_FILE, STATE_FILE = "messy_datetimes_forms.jsonl.gz", "messy_datetimes_sampling_state.json.gz"


def add_arguments(p):
    from messy_datetimes.tiers import add_data_argument
    p.add_argument("--by", default="family", choices=["family", "language", "property", "zone"],
                   help="the strata (default family, the paper's)")
    p.add_argument("--per-stratum", type=int, default=40, help="forms drawn per stratum (default 40, the paper's)")
    p.add_argument("--seed", type=int, default=20261018, help="the seed of the uniforms (default 20261018, the paper's draw)")
    p.add_argument("--out", help="the sample, .jsonl.gz (default sample_<by>_seed<seed>.jsonl.gz)")
    p.add_argument("--check", action="store_true", help="the paper's draw only: compare the result with the silver tier")
    add_data_argument(p)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def load(a):
    from messy_datetimes import sampling
    from messy_datetimes.tiers import fetch, read_jsonl, read_tier
    t = time.time()
    forms = list(read_jsonl(fetch(FORMS_FILE, a.data)))
    with gzip.open(fetch(STATE_FILE, a.data), "rt", encoding="utf-8") as f:
        state = json.load(f)
    frame = sampling.Frame(forms, state, read_tier("bronze", a.data))
    log(f"frame: {sum(len(v) for v in frame.strings.values()):,} strings, {len(frame.forms):,} forms ({time.time() - t:.0f} s)")
    return frame


def paper_sample(a, frame):
    """the paper's draw by family, its weights, and its rows: silver's when the draw is the paper's in full"""
    from messy_datetimes import sampling
    from messy_datetimes.rules import CLEAN_ISO_FAMILY
    from messy_datetimes.tiers import read_tier
    exact = a.per_stratum == sampling.FORMS
    if not exact:                                       # the control strings are shipped for the paper's draw alone
        frame.control = {}
    # a row of a form that left the pool after the draw is not part of the sample; its row id stays unused
    drawn = [(k, fam, sk, s) for k, (fam, sk, s) in enumerate(sampling.draw_paper(frame, a.per_stratum), start=1)
             if s is not None]
    row_ids, drawn = [k for k, _, _, _ in drawn], [d[1:] for d in drawn]
    families = {f: ids for f, ids in frame.sampled_forms().items() if exact or f != CLEAN_ISO_FAMILY}
    t = time.time()
    if exact:
        pi = sampling.released_inclusion(frame)
    else:
        pis = sampling.inclusion_probabilities([[frame.forms[sk]["records"] for sk in ids] for ids in families.values()],
                                               k=a.per_stratum)
        pi = {sk: p for ids, ps in zip(families.values(), pis) for sk, p in zip(ids, ps)}
    log(f"inclusion probabilities: {len(pi):,} forms in {len(families)} families ({time.time() - t:.0f} s)")
    floored = sampling.floor_unseen(pi, [sk for _, sk, _ in drawn])
    if floored:
        log(f"{floored} drawn forms the simulation never drew: pi = 1/{sampling.SIMS + 1}")
    unit_occ = {sk: f["records"] - f["sentinel_records"] for sk, f in frame.forms.items()}
    cell_occ, cell_task = defaultdict(float), {}
    for fam, ids in families.items():
        cell_occ[fam] = sum(frame.forms[sk]["records"] for sk in ids) - sum(frame.forms[sk]["sentinel_records"] for sk in ids)
        cell_task[fam] = None if fam == CLEAN_ISO_FAMILY else frame.forms[ids[0]]["task"]
    if exact:
        silver = {r["value"]: r for r in read_tier("silver", a.data)}
        rows = []
        for fam, sk, s in drawn:
            r = silver.get(s[0])
            if r is None:
                raise SystemExit(f"the paper's draw holds {s[0]!r}, which the silver tier does not")
            rows.append(dict(r))
    else:
        rows = frame.rows([s for _, _, s in drawn], read_tier("bronze", a.data))
    meta = [{"unit": sk, "cell": fam, "excluded": r["excluded"], "label": r["label"]} for (fam, sk, _), r in zip(drawn, rows)]
    weights = sampling.ht_weights(meta, unit_occ, pi, cell_occ, cell_task)
    for k, r, w in zip(row_ids, rows, weights):
        r["sample_row_id"], r["score_weight"] = k, w
        r["task"] = cell_task[r["family"]] if r["family"] != CLEAN_ISO_FAMILY else r.get("task")
    tasks = sampling.paper_tasks(meta, unit_occ, pi)
    differ = {c: t for c, t in tasks.items() if cell_task[c] is not None and cell_task[c] != t}
    if differ:
        log(f"note: {len(differ)} families whose sample would give another task than the tiers record: {sorted(differ)[:5]}")
    return rows


def strata_sample(a, frame):
    """a fresh draw over any strata, uniforms hashed with the seed, bronze labels"""
    from messy_datetimes import sampling
    strata = sampling.units_by_stratum(frame, a.by)
    drawn = sampling.draw_strata(strata, a.seed, a.per_stratum)
    keys = {s: sorted(units, key=lambda k: (k[1], str(k[0]))) for s, units in strata.items()}
    t = time.time()
    pis = sampling.inclusion_probabilities([[sum(x for _, x in strata[s][k]) for k in ks] for s, ks in keys.items()],
                                           k=a.per_stratum)
    log(f"inclusion probabilities: {sum(map(len, pis)):,} units in {len(pis)} strata ({time.time() - t:.0f} s)")
    pi = {k: p for ks, ps in zip(keys.values(), pis) for k, p in zip(ks, ps)}
    floored = sampling.floor_unseen(pi, [key for _, key, _, _ in drawn])
    if floored:
        log(f"{floored} drawn units the simulation never drew: pi = 1/{sampling.SIMS + 1}")
    task_of = lambda key: frame.forms[key[1]]["task"]
    unit_occ, cell_occ = {}, defaultdict(float)
    for s, units in strata.items():
        for key, members in units.items():
            occ = sum(x for st, x in members if st[4] != "sentinel")
            unit_occ[key] = occ
            cell_occ[(s, task_of(key))] += occ
    cell_task = {c: c[1] for c in cell_occ}
    from messy_datetimes.tiers import read_tier
    rows, meta = frame.rows([st for _, _, st, _ in drawn], read_tier("bronze", a.data)), []
    for (stratum, key, st, _), r in zip(drawn, rows):
        r["task"] = task_of(key)
        meta.append({"unit": key, "cell": (stratum, task_of(key)), "excluded": r["excluded"], "label": r["label"]})
    weights = sampling.ht_weights(meta, unit_occ, pi, cell_occ, cell_task)
    for k, ((stratum, _, _, _), r, w) in enumerate(zip(drawn, rows, weights), start=1):
        r["sample_row_id"], r["score_weight"] = k, w
        if a.by != "family":
            r["stratum"] = stratum
    return rows


def check(rows, a) -> int:
    """compare the paper's draw with the silver tier: strings, order, family, form, records, task, weight"""
    from messy_datetimes.tiers import read_tier
    silver = list(read_tier("silver", a.data))
    ok = len(rows) == len(silver)
    fields = ("value", "sample_row_id", "family", "pattern_id", "records", "task", "excluded", "label")
    differ = defaultdict(int)
    max_dw = 0.0
    for r, s in zip(rows, silver):
        for f in fields:
            differ[f] += r.get(f) != s.get(f)
        if (r["score_weight"] is None) != (s["score_weight"] is None):
            differ["score_weight (None)"] += 1
        elif r["score_weight"] is not None:
            max_dw = max(max_dw, float(abs(r["score_weight"] - s["score_weight"])))
    ok = bool(ok and not any(differ.values()) and max_dw <= 1e-12)
    print(json.dumps({"rows": len(rows), "silver_rows": len(silver), "fields_differing": dict(differ),
                      "max_score_weight_difference": max_dw, "equal": ok}, indent=1))
    return 0 if ok else 1


def main(a) -> int:
    from messy_datetimes import sampling
    paper = a.by == "family" and a.seed == sampling.SEED
    if a.check and not (paper and a.per_stratum == sampling.FORMS):
        raise SystemExit("--check compares the paper's draw (the defaults) with the silver tier")
    frame = load(a)
    t = time.time()
    rows = paper_sample(a, frame) if paper else strata_sample(a, frame)
    out = Path(a.out or f"sample_{a.by}_seed{a.seed}.jsonl.gz")
    with gzip.GzipFile(out, "wb", compresslevel=9, mtime=0) as g:
        for r in rows:
            g.write((json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
    by_task = defaultdict(int)
    for r in rows:
        if r["score_weight"] is not None:
            by_task[r["task"]] += 1
    log(f"{len(rows):,} strings drawn ({time.time() - t:.0f} s), scored per task {dict(by_task)}: {out}")
    return check(rows, a) if a.check else 0
