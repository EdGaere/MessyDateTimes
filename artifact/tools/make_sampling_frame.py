"""
make_sampling_frame.py: the two support files of `messy-datetimes sample`, built from the paper's own draw inputs.

    messy_datetimes_forms.jsonl.gz           one row per form of the benchmark (the 144,500 forms of the families and
                                             the 217 canonical ISO forms of the control stratum): its family, field
                                             skeleton, records, sentinel records, strings and the records by
                                             schema.org property
    messy_datetimes_sampling_state.json.gz   what the paper's draw used beyond the pool and the bronze tier: the
                                             uniforms of the forms the first release (wdc.1) drew, replayed; the strings
                                             wdc.1 drew, which carry over; the pool rows bronze does not hold as they
                                             were drawn (the sentinel strings, the four values split across two forms,
                                             the control strings of the forms the draw picks)

Two steps, each where its data lives:

    # gpu01, beside the scan: records of the NEW forms by property, from the scan's exemplar rows (standard library)
    python3 make_sampling_frame.py properties <scan out dir> <new_form_ids.tsv> <scan code dir> <new_form_props.json> [procs]

    # gpu02: the two files
    python make_sampling_frame.py build --bench <bench_full> --pool <pool_full.parquet> --wdc1-sample <wdc.1 family_sample.jsonl>
        --known <known_full.json> --new-props <new_form_props.json> --tiers <release dir> --out <dir>
        [--bench-at-draw <the bench directory as the draw left it>]

--bench-at-draw: the canonical filter was applied to the trimmed string after the paper's draw (trim_canonical.py), and
the paper did not draw again. <bench_full> then holds the frame as it is now (trimmed_canonical.json, forms_drawn.json),
the other directory inclusion.json, prn_forms.json and family_sample.jsonl as the draw left them; the state gains
"after_draw": the forms that left, with their records, uniform and rows of the sample when drawn, the records the forms
that lost strings had then, and the forms each changed family keeps of those drawn.

The forms' records are the Horvitz-Thompson inputs of the paper (inclusion.json: the records of a form's strings outside
the dm_ambiguous filter, sentinel strings included; sentinel_occ.json: their sentinel share), so the draw and the
weights the container computes are the paper's.
"""
import argparse
import glob
import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from os import path

SKIP = {"merchantReturnDays", "opens", "closes", "cutoffTime"}   # agg_full.py: left out of every count
CLEAN = "CLEAN ISO VARIANT (out of scope)"


# ---- step 1 (gpu01): records of the new forms by property --------------------------------------------------------
_REGISTRY, _FORM_OF = None, None


def _init(registry_file, code):
    """a worker: the registry of new forms (form -> sk_id) and the scan's form_of, loaded once"""
    global _REGISTRY, _FORM_OF
    sys.path.insert(0, code)
    from scan_nquads_full import form_of
    _REGISTRY, _FORM_OF = {}, form_of
    for line in open(registry_file, encoding="utf-8"):
        fm, i = line.rstrip("\n").rsplit("\t", 1)
        _REGISTRY[fm] = int(i)


def _read_occ(f):
    """{(sk_id, prop): exemplar rows} of one part's occ file, the forms by the scan's own form_of"""
    registry, form_of = _REGISTRY, _FORM_OF
    out = Counter()
    try:
        for line in gzip.open(f, "rt", encoding="utf-8"):
            c = line.rstrip("\n").split("\t")
            if len(c) < 6 or c[1] in SKIP:
                continue
            sk = registry.get(form_of(c[0].replace("\\\\", "\\")))
            if sk is not None:
                out[(sk, c[1])] += 1
    except (EOFError, OSError):
        return f, None
    return f, out


def properties(a):
    from multiprocessing import Pool
    files = sorted(glob.glob(path.join(a.scan, "occ", "*.tsv.gz")))
    by_form, bad = defaultdict(Counter), []
    with Pool(a.procs, initializer=_init, initargs=(a.registry, a.code)) as pool:
        for f, c in pool.imap_unordered(_read_occ, files, chunksize=8):
            if c is None:
                bad.append(f); continue
            for (sk, prop), n in c.items():
                by_form[sk][prop] += n
    json.dump({"files": len(files), "unreadable": bad, "unit": "exemplar rows",
               "by_form": {str(sk): dict(c) for sk, c in sorted(by_form.items())}}, open(a.out, "w"))
    print(f"{len(by_form)} new forms with properties from {len(files)} occ files, {len(bad)} unreadable")


# ---- step 2 (gpu02): the forms table and the sampling state --------------------------------------------------------
def build(a):
    import duckdb
    import pyarrow as pa
    B = a.bench
    fams = [json.loads(l) for l in open(path.join(B, "families_full.jsonl"), encoding="utf-8")]
    clean = [json.loads(l) for l in open(path.join(B, "clean_iso_full.jsonl"), encoding="utf-8")]
    inc = json.load(open(path.join(B, "inclusion.json")))
    sent = json.load(open(path.join(B, "sentinel_occ.json")))
    prn = json.load(open(path.join(B, "prn_forms.json")))
    known = json.load(open(a.known))
    newp = json.load(open(a.new_props))["by_form"]
    silver = {r["value"]: r for r in map(json.loads, gzip.open(path.join(a.tiers, "messy_datetimes_silver.jsonl.gz"), "rt", encoding="utf-8"))}
    sample = [json.loads(l) for l in open(path.join(B, "family_sample.jsonl"), encoding="utf-8")]

    # the family tasks the tiers record (bronze: silver's task for the families silver holds, else the NONE share)
    task, bronze_rows = {}, {}
    for line in gzip.open(path.join(a.tiers, "messy_datetimes_bronze.jsonl.gz"), "rt", encoding="utf-8"):
        r = json.loads(line)
        task.setdefault(r["family"], r["task"])
        bronze_rows[r["value"]] = (r["pattern_id"], r["records"], r["language"])

    con = duckdb.connect()
    con.register("ft", pa.table({"sk_id": [r["sk_id"] for r in fams] + [r["sk_id"] for r in clean],
                                 "family": [r["family"] for r in fams] + [CLEAN] * len(clean)}))
    per_form = {int(sk): n for sk, n in con.execute(f"""
        SELECT s.sk_id, count(*) FROM read_parquet('{a.pool}') s JOIN ft USING (sk_id) WHERE NOT s.dm_ambiguous
        GROUP BY 1""").fetchall()}

    # forms table
    rows = []
    for r, fam in [(r, r["family"]) for r in fams] + [(r, CLEAN) for r in clean]:
        sk = r["sk_id"]
        i = inc.get(str(sk))
        if i is not None:
            assert i["family"] == fam, (sk, i["family"], fam)
        if sk < 1_000_001:
            props, unit = {p: n for p, n in known.get(str(sk), {}).get("by_prop", {}).items()}, "records"
        else:
            props, unit = newp.get(str(sk), {}), "exemplar rows"
        rows.append({"pattern_id": sk, "form": r["form"], "family": fam, "field_skeleton": r.get("field_skeleton"),
                     "task": task.get(fam) if fam != CLEAN else None,
                     "records": i["occ"] if i else 0.0, "sentinel_records": float(sent["form"].get(str(sk), 0.0)),
                     "strings": per_form.get(sk, 0), "records_scan": r.get("n_occ"),
                     "by_property": dict(sorted(props.items(), key=lambda kv: (-kv[1], kv[0]))),
                     "by_property_unit": unit if props else None})
    assert sum(r["records"] > 0 for r in rows) == len(inc), (sum(r["records"] > 0 for r in rows), len(inc))
    fam_sent = defaultdict(float)
    for r in rows:
        fam_sent[r["family"]] += r["sentinel_records"]
    for f, n in sent["family"].items():
        assert abs(fam_sent[f] - n) <= 1e-9 * max(1.0, n), (f, fam_sent[f], n)

    # pool rows of the families that bronze does not hold as such: the sentinel strings, and values split across forms
    pool = con.execute(f"""SELECT s.value, s.sk_id, s.n_occ, s.lang, ft.family FROM read_parquet('{a.pool}') s JOIN ft USING (sk_id)
                           WHERE NOT s.dm_ambiguous AND ft.family <> '{CLEAN}'""").fetchall()
    by_value = defaultdict(list)
    for v, sk, n, lang, fam in pool:
        by_value[v].append([int(sk), n, lang or ""])
    split = {v: rs for v, rs in by_value.items() if len(rs) > 1}
    assert all(v in bronze_rows for v in split)
    extras = []
    sys.path.insert(0, a.src)
    from messy_datetimes.rules import system_input
    hard = hard_case_function(a.hard_cases)
    fam_of = {r["sk_id"]: r["family"] for r in fams}
    for v, rs in sorted(by_value.items()):
        if v in bronze_rows:
            continue
        assert len(rs) == 1, v
        sk, n, lang = rs[0]
        sv = silver.get(v)
        s = system_input(v)
        extras.append({"id": "b" + hashlib.blake2b(v.encode(), digest_size=8).hexdigest(), "value": v, "input": s,
                       "label": sv["label"] if sv else None, "label_certain": sv["label_certain"] if sv else None,
                       "label_source": sv["label_source"] if sv else None, "first_reading": sv["first_reading"] if sv else None,
                       "family": fam_of[sk], "task": task.get(fam_of[sk]), "pattern_id": sk, "language": lang, "records": n,
                       "hard_case": hard(s), "excluded": "sentinel"})
    # the control stratum: the strings of the canonical forms the paper's draw picks (the stratum is out of scope; its
    # 6.6 m strings are not shipped). Drawn forms: those of the sample
    control_forms = sorted({r["sk_id"] for r in sample if r["family"] == CLEAN})
    con.register("cf", pa.table({"sk_id": control_forms}))
    control = [[v, int(sk), n, lang or ""] for v, sk, n, lang in con.execute(f"""
        SELECT s.value, s.sk_id, s.n_occ, s.lang FROM read_parquet('{a.pool}') s JOIN cf USING (sk_id) WHERE NOT s.dm_ambiguous
        ORDER BY 2, 1""").fetchall()]
    wdc1 = defaultdict(list)
    for r in map(json.loads, open(a.wdc1_sample, encoding="utf-8")):
        wdc1[str(r["sk_id"])].append(r["raw"])
    # a wdc.1 form's strings carry over only where the control forms keep them; the control rows hold only the
    # strings the draw can use: every string of a hash-drawn control form, the carried ones of the others
    carried_control = {sk for sk in control_forms if str(sk) in wdc1}
    control = [c for c in control if c[1] not in carried_control or c[0] in set(wdc1[str(c[1])])]
    after = None
    if a.bench_at_draw:
        tc = json.load(open(path.join(B, "trimmed_canonical.json")))
        inc0 = json.load(open(path.join(a.bench_at_draw, "inclusion.json")))
        prn0 = json.load(open(path.join(a.bench_at_draw, "prn_forms.json")))
        rows0 = Counter(json.loads(l)["sk_id"] for l in open(path.join(a.bench_at_draw, "family_sample.jsonl"), encoding="utf-8"))
        now = {r["pattern_id"]: r["records"] for r in rows}
        gone = {}
        for sk, w in sorted(tc["whole_forms"].items(), key=lambda kv: int(kv[0])):
            assert int(sk) not in now and inc0[sk]["family"] == w["family"], sk
            u, origin = prn0[sk]
            gone[sk] = {"form": w["form"], "family": w["family"], "records": inc0[sk]["occ"],
                        "u": u if origin == "replay" else None, "rows": rows0.get(int(sk), 0)}
        at_draw = {sk: inc0[sk]["occ"] for sk in sorted(tc["part_forms"], key=int)}
        for sk, n in at_draw.items():                      # a form that lost strings lost their records, no others
            assert abs(n - now[int(sk)] - tc["part_forms"][sk]["records"]) <= 1e-6, (sk, n, now[int(sk)])
        same = [sk for sk, i in inc0.items() if sk not in gone and sk not in at_draw]
        assert all(inc0[sk]["occ"] == inc[sk]["occ"] for sk in same) and len(same) + len(at_draw) == len(inc)
        after = {"about": "the canonical filter applied to the trimmed string after the draw (trim_canonical.py): "
                          "the draw is replayed on the frame as drawn, the rows of the forms that left are dropped",
                 "rule": tc["rule"], "strings_gone": tc["strings"], "records_gone": tc["all"],
                 "forms_gone": gone, "records_at_draw": at_draw,
                 "forms_drawn": json.load(open(path.join(B, "forms_drawn.json")))}
    state = {
        "about": "messy-datetimes sample: the paper's draw beyond the pool (make_samples_full.py, inclusion_full.py)",
        "draw": {"forms_per_family": 40, "strings_per_form": 3, "seed": 20261018, "pi_simulations": 20000, "pi_seed": 7},
        "form_u_replayed": {sk: u for sk, (u, origin) in sorted(prn.items(), key=lambda kv: int(kv[0])) if origin == "replay"},
        "wdc1_strings": dict(sorted(wdc1.items(), key=lambda kv: int(kv[0]))),
        "split_values": dict(sorted(split.items())),
        "sentinel_rows": extras,
        "control_forms_drawn": control_forms,
        "control_rows": control,
    }
    if after:
        state["after_draw"] = after
    out_forms = path.join(a.out, "messy_datetimes_forms.jsonl.gz")
    with gzip.GzipFile(out_forms, "wb", compresslevel=9, mtime=0) as g:
        for r in rows:
            g.write((json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
    out_state = path.join(a.out, "messy_datetimes_sampling_state.json.gz")
    with gzip.GzipFile(out_state, "wb", compresslevel=9, mtime=0) as g:
        g.write(json.dumps(state, ensure_ascii=False).encode("utf-8"))
    for f in (out_forms, out_state):
        print(f"{hashlib.sha256(open(f, 'rb').read()).hexdigest()}  {path.basename(f)}  {path.getsize(f):,} bytes")
    print(f"forms {len(rows)} (sampled {len(inc)}), replayed u {len(state['form_u_replayed'])}, wdc.1 forms {len(wdc1)}, "
          f"split values {len(split)}, sentinel rows {len(extras)}, control forms {len(control_forms)}, control rows {len(control)}")
    if after:
        print(f"after the draw: forms gone {sorted(after['forms_gone'])}, forms with fewer records "
              f"{sorted(after['records_at_draw'])}, forms kept of those drawn {after['forms_drawn']}")


def hard_case_function(file):
    """hard_cases.PATTERNS of the release (make_release.py's hard_case), without its counting pass"""
    src = open(file, encoding="utf-8").read()
    ns = {}
    exec(src[:src.index("task_of =")].replace("BRONZE, SCORES, OUT = sys.argv[1:4]", ""), ns)
    patterns = ns["PATTERNS"]
    return lambda s: next((key for key, _, _, _, rule in patterns if rule(s)), None)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("properties")
    p.add_argument("scan"); p.add_argument("registry"); p.add_argument("code"); p.add_argument("out")
    p.add_argument("procs", nargs="?", type=int, default=4)
    b = sub.add_parser("build")
    for k in ("bench", "pool", "wdc1-sample", "known", "new-props", "tiers", "out", "hard-cases"):
        b.add_argument(f"--{k}", required=True)
    b.add_argument("--bench-at-draw", default=None)
    b.add_argument("--src", default=path.join(path.dirname(path.abspath(__file__)), "..", "src"))
    a = ap.parse_args()
    properties(a) if a.step == "properties" else build(a)
