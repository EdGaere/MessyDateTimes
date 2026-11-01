"""
aggregate.py: the scan's per-part outputs (scan.py: counts/ + occ/) summed into the inputs of the pool (the paper's
full/agg_full.py and full/props_full.py, unchanged in what they compute).

    known_full.json     {sk_id: {"occ": n, "by_prop": {prop: n}}} for the known forms, every record of the scan
                        (records = N-Quads, not deduplicated per subject)
    new_forms.jsonl     one row per NEW form: sk_id, form, example (most frequent trimmed exemplar), n_occ (records),
                        n_rows (exemplar rows kept), n_sites
    new_units.jsonl     the same forms in the purity layout (sk_id, skeleton, example, n_occ, n_strings), the input of
                        the filter questionnaire, the rules and the field skeletons
    new_strings.tsv.gz  value  sk_id  n_rows  lang  n_sites : the distinct exemplar values of the new forms, escaped as
                        the extraction's values (\\n for a line break, \\\\ for a backslash)
    new_form_ids.tsv    form  sk_id : the registry. Append-only: a form keeps its sk_id across runs, so readings and the
                        fixed per-item random numbers drawn for it stay valid; new forms get the next ids from FIRST_NEW
    agg_summary.json    parts read, totals
    props_full.json     the value counts per date-typed property, summed over every part (the filtering table)

SKIP properties are left out of every count: merchantReturnDays (integer-valued in practice) and the three properties
whose schema.org range is Time alone, opens, closes and cutoffTime (opening hours are about half the full scan's
records and would make the benchmark one of abstention). A new form's records are the scan's form counter times the
share of its exemplar rows outside SKIP.
"""
import glob
import gzip
import json
from collections import Counter, defaultdict
from multiprocessing import Pool
from os import path

from messy_datetimes.rebuild.scan import _PAD, form_of

SKIP = {"merchantReturnDays", "opens", "closes", "cutoffTime"}
FIRST_NEW = 1_000_001
_ENV = {"__builtins__": {}, "Counter": lambda x=None: x or {}, "defaultdict": lambda f=None, x=None: x or {}, "dict": dict}


def lit(t):
    """a counts field: a dict, or (parts written by an early version of the scan) its repr(), some holding Counter(...)"""
    return eval(t, _ENV) if isinstance(t, str) else t


def read_counts(f):
    d = json.load(open(f))
    try:
        props, known, new = lit(d["props"]), lit(d["known_forms"]), lit(d["new_forms"])
    except Exception:
        return None
    return d["class"] + "__part_" + str(d["part"]), props, known, new


def read_occ(f):
    """{(form value, prop): [rows, {lang: n}, {site}, form, trimmed]} from one part's exemplar rows"""
    rows = {}
    try:
        for line in gzip.open(f, "rt", encoding="utf-8"):
            c = line.rstrip("\n").split("\t")
            if len(c) < 6:
                continue
            k = (c[0], c[1])                                   # escaped as the extraction parquet's values
            r = rows.setdefault(k, [0, Counter(), set()])
            r[0] += 1; r[1][c[5]] += 1; r[2].add(c[4])
    except (EOFError, OSError):
        return f, None
    # the form as the scan counted it: form_of of the real value (one backslash where the TSV has two)
    return f, {k: (n, dict(l), list(s), form_of(k[0].replace("\\\\", "\\")), _PAD.sub("", k[0]))
               for k, (n, l, s) in rows.items()}


def aggregate(scan_dir: str, build_dir: str, procs: int = 8) -> dict:
    """
    :param scan_dir: the scan's out directory (counts/, occ/)
    :param build_dir: where the aggregates go; an existing new_form_ids.tsv there is the registry and is extended
    :param procs: processes
    :return: the summary (also agg_summary.json)
    """
    cfiles = sorted(glob.glob(path.join(scan_dir, "counts", "*.json")))
    known, new, parts, bad = defaultdict(Counter), Counter(), set(), 0
    with Pool(procs) as pool:
        for res in pool.imap_unordered(read_counts, cfiles, chunksize=16):
            if res is None:
                bad += 1; continue
            p, props, kn, nw = res
            parts.add(p)
            for key, n in kn.items():
                sk, prop = key.rsplit("|", 1)
                if prop not in SKIP:
                    known[int(sk)][prop] += n
            new.update(nw)
        ofiles = [path.join(scan_dir, "occ", p + ".tsv.gz") for p in sorted(parts)]
        val = defaultdict(lambda: [0, Counter(), set(), None, None])   # value -> rows, langs, sites, form, trimmed
        fprop = defaultdict(Counter)                             # form -> {skip/keep: rows}
        unread = 0
        # parts in name order: a value's most common language is then the first seen among equals (the paper's
        # unordered pass left such ties to the processes' timing: 115 of 1,173,992 exemplars of 2024-12)
        for f, rows in pool.imap(read_occ, [f for f in ofiles if path.exists(f)], chunksize=8):
            if rows is None:
                unread += 1; continue
            for (v, prop), (n, langs, sites, fm, trimmed) in rows.items():
                fprop[fm]["skip" if prop in SKIP else "keep"] += n
                if prop in SKIP:
                    continue
                a = val[v]; a[0] += n; a[1].update(langs); a[2].update(sites); a[3] = fm; a[4] = trimmed
    reg_file = path.join(build_dir, "new_form_ids.tsv")
    reg = {}
    if path.exists(reg_file):
        for line in open(reg_file, encoding="utf-8"):
            fm, i = line.rstrip("\n").rsplit("\t", 1)
            reg[fm] = int(i)
    nxt = max(reg.values(), default=FIRST_NEW - 1) + 1
    by_form = defaultdict(list)
    for v, a in val.items():
        by_form[a[3]].append(v)
    added = 0
    with open(reg_file, "a", encoding="utf-8") as f:
        for fm, n in sorted(new.items(), key=lambda kv: (-kv[1], kv[0])):
            if fm not in reg and fm in by_form:
                reg[fm] = nxt; f.write(f"{fm}\t{nxt}\n"); nxt += 1; added += 1
    nf, nrec = 0, 0
    with open(path.join(build_dir, "new_forms.jsonl"), "w", encoding="utf-8") as fo, \
            open(path.join(build_dir, "new_units.jsonl"), "w", encoding="utf-8") as uo, \
            gzip.open(path.join(build_dir, "new_strings.tsv.gz"), "wt", encoding="utf-8") as so:
        so.write("value\tsk_id\tn_rows\tlang\tn_sites\n")
        for fm, n in sorted(new.items(), key=lambda kv: (-kv[1], kv[0])):
            if fm not in by_form:
                continue
            keep, skip = fprop[fm]["keep"], fprop[fm]["skip"]
            occ = round(n * keep / (keep + skip)) if keep + skip else 0
            if occ == 0:
                continue
            vs = sorted(by_form[fm], key=lambda v: (-val[v][0], v))
            sites = set().union(*(val[v][2] for v in vs))
            trim = Counter()
            for v in vs:
                trim[val[v][4]] += val[v][0]
            ex = min(trim, key=lambda t: (-trim[t], t))
            fo.write(json.dumps({"sk_id": reg[fm], "form": fm, "example": ex, "n_occ": occ,
                                 "n_rows": sum(val[v][0] for v in vs), "n_sites": len(sites)}, ensure_ascii=False) + "\n")
            uo.write(json.dumps({"sk_id": reg[fm], "skeleton": fm, "example": ex, "n_occ": occ, "n_strings": len(trim)},
                                ensure_ascii=False) + "\n")
            nf += 1; nrec += occ
            for v in vs:
                a = val[v]
                esc = v.replace("\t", " ").replace("\n", " ")
                so.write(f"{esc}\t{reg[fm]}\t{a[0]}\t{a[1].most_common(1)[0][0]}\t{len(a[2])}\n")
    json.dump({sk: {"occ": sum(c.values()), "by_prop": dict(c)} for sk, c in sorted(known.items())},
              open(path.join(build_dir, "known_full.json"), "w"))
    summary = {"parts": len(parts), "unreadable_counts": bad, "unreadable_occ": unread,
               "known_forms_seen": len(known), "known_occ": sum(sum(c.values()) for c in known.values()),
               "new_forms": nf, "new_occ": nrec, "new_forms_without_exemplar": sum(1 for fm in new if fm not in by_form),
               "registry_size": len(reg), "registry_added": added}
    json.dump(summary, open(path.join(build_dir, "agg_summary.json"), "w"), indent=1)
    return summary


def _read_props(f):
    d = json.load(open(f))
    try:
        props, stats = lit(d["props"]), lit(d["stats"])
    except Exception:
        return None
    out = defaultdict(Counter)
    for prop, by_type in props.items():
        for counts in by_type.values():
            out[prop].update(counts)
    return stats, out


def property_counts(scan_dir: str, dest: str, procs: int = 8) -> dict:
    """
    :param scan_dir: the scan's out directory
    :param dest: props_full.json: {"parts", "unreadable", "stats", "by_prop": {prop: {class: n}}, "total": {class: n}}
    """
    files = sorted(glob.glob(path.join(scan_dir, "counts", "*.json")))
    by_prop, stats, parts, bad = defaultdict(Counter), Counter(), 0, 0
    with Pool(procs) as pool:
        for res in pool.imap_unordered(_read_props, files, chunksize=16):
            if res is None:
                bad += 1; continue
            st, bp = res
            parts += 1
            stats.update({k: v for k, v in st.items() if isinstance(v, int)})
            for p, c in bp.items():
                by_prop[p].update(c)
    total = Counter()
    for c in by_prop.values():
        total.update(c)
    out = {"parts": parts, "unreadable": bad, "stats": stats, "by_prop": {p: dict(c) for p, c in sorted(by_prop.items())},
           "total": dict(total)}
    json.dump(out, open(dest, "w"), indent=1)
    return out
