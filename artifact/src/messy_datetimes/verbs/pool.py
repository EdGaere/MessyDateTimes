"""
pool: apply the other six filters of the paper's filtering table (section "Record filtering") and build the pool from a scan (`scan --out`): the properties holding a time
or a count (left out by the scan's aggregation), placeholder dates and epochs (rules on the form), surrounding text or
several dates and neither a date nor a time (the reader's questionnaire on each form), near-canonical ISO 8601 (a rule
on the form; class A forms become the scored-apart control), order-ambiguous numeric dates (dtlex, per string). Then
the families, and the bronze reader input (`label --tier POOL`).

    messy-datetimes pool --scan 2024-12 --out pool/          the paper's pool, from the released scan aggregates
    messy-datetimes pool --scan scan/ --out pool/ --extraction 2024-12 --judgments 2024-12
    messy-datetimes pool --scan scan_2025/ --out pool_2025/ --judgments 2024-12 \\
        --reader-url http://127.0.0.1:8000/v1 --reader-model gemma-4-31B-it

A form already judged (--judgments: rows with sk_id or skeleton and the questionnaire's answers; 2024-12 = the
paper's judgments of the 144,718 forms that reach its pool) is not asked again; every other form goes to the reader, and a form the reader
cannot judge leaves the pool. The 2024-12 scan counted the extraction harvest's forms only, so its pool also needs the
extraction (--extraction 2024-12, or a directory with distinct_strings.parquet, skeletons.jsonl, skeletons_v2.jsonl,
gemma_purity.jsonl, rules_purity.jsonl); a scan with no known forms needs none. --scan 2024-12 reads the released
aggregates of the paper's scan, so the pool is rebuilt without the 1.7 TB scan. The released 2024-12 files hold only
the 144,718 forms that reach the pool and their strings: the forms the filters discard, whose strings carry surrounding
text such as bylines, are left out. OUT/build/pool_full.parquet then holds the strings of the retained forms; the
families, the clean ISO forms and the bronze input are the paper's.

Outputs: OUT/newp/ (new_units, new_rules_purity, new_skeletons_v2, new_gemma_purity), OUT/build/ (pool_full.parquet,
purity/, families_full.jsonl, clean_iso_full.jsonl, pool_summary.json), OUT/bronze/bronze_manifest.jsonl.
"""
import gzip
import json
import shutil
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

EPILOG = __doc__.split("\n\n", 1)[1]
QUESTIONNAIRE_KEYS = ["canonical", "near_canonical", "context", "url_or_code", "multiple", "relative", "non_gregorian",
                      "date", "has_time", "language"]


RELEASE_FILES = {"scan": "wdc_2024-12_scan_aggregates.tar.gz", "purity": "wdc_2024-12_extraction_purity.tar.gz",
                 "strings": "wdc_2024-12_extraction_strings.parquet", "judgments": "wdc_2024-12_form_judgments.jsonl.gz"}


def add_arguments(p):
    from messy_datetimes.tiers import add_data_argument
    p.add_argument("--scan", required=True, help="the scan's output directory (scan --out), with agg/; or 2024-12")
    p.add_argument("--out", default="pool", help="output directory (default pool/)")
    p.add_argument("--extraction", help="the extraction harvest of the known forms (needed when the scan knew forms)")
    p.add_argument("--judgments", help="comma-separated files of forms already judged by the reader (JSONL)")
    p.add_argument("--reader-url", help="the reader's OpenAI-compatible endpoint, for the forms not judged yet")
    p.add_argument("--reader-model", default="gemma-4-31B-it", help="the served model (default gemma-4-31B-it)")
    p.add_argument("--workers", type=int, default=48, help="concurrent reader requests (default 48)")
    p.add_argument("--procs", type=int, default=24, help="processes of the rules and features (default 24)")
    add_data_argument(p)


def released(name: str, data: str) -> Path:
    """a 2024-12 support file of the release, a tar unpacked once into the data directory"""
    import tarfile
    from messy_datetimes.tiers import data_dir, fetch
    f = fetch(RELEASE_FILES[name], data)
    if not f.name.endswith(".tar.gz"):
        return f
    d = data_dir(data) / f.name[:-len(".tar.gz")]
    if not (d / ".unpacked").exists():
        d.mkdir(parents=True, exist_ok=True)
        with tarfile.open(f) as t:
            t.extractall(d, filter="data")
        (d / ".unpacked").touch()
    return d


def log(*a):
    print(*a, flush=True, file=sys.stderr)


def _open(f):
    return gzip.open(f, "rt", encoding="utf-8") if str(f).endswith(".gz") else open(f, encoding="utf-8")


def _rate(batch):
    from messy_datetimes.rebuild.purity import rate
    return [{"sk_id": u["sk_id"], **rate(u["example"])} for u in batch]


def _skeleton(batch):
    from messy_datetimes.rebuild.purity import field_skeleton
    return [{"sk_id": u["sk_id"], "field_skeleton": field_skeleton(u["example"])} for u in batch]


def _per_unit(fn, units, procs, dest):
    batches = [units[i:i + 2000] for i in range(0, len(units), 2000)]
    with Pool(procs) as p, open(dest, "w", encoding="utf-8") as f:
        for rows in p.imap(fn, batches):
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")


def judge(units, newp: Path, judgments: str, reader, workers: int):
    """new_gemma_purity.jsonl: the questionnaire's answers per new form, from the judged forms, else the reader"""
    from messy_datetimes.rebuild import purity
    by_id, by_form = {}, {}
    for f in (judgments.split(",") if judgments else []):
        for r in map(json.loads, _open(f)):
            labels = {k: r[k] for k in QUESTIONNAIRE_KEYS}
            if "skeleton" in r:
                by_form[r["skeleton"]] = labels
            elif "sk_id" in r:
                by_id[r["sk_id"]] = labels
    dest = newp / "new_gemma_purity.jsonl"
    done = {json.loads(l)["sk_id"] for l in open(dest)} if dest.exists() else set()
    todo, n_cached = [], 0
    with open(dest, "a", encoding="utf-8") as f:
        for u in units:
            if u["sk_id"] in done:
                continue
            labels = by_form.get(u["skeleton"]) or by_id.get(u["sk_id"])
            if labels is not None:
                f.write(json.dumps({"sk_id": u["sk_id"], **labels}, ensure_ascii=False) + "\n"); n_cached += 1
            else:
                todo.append(u)
    log(f"questionnaire: {len(done)} forms already in {dest.name}, {n_cached} from the judgments, {len(todo)} to ask")
    if not todo:
        return
    if reader is None:
        # as the paper's labelling: a form without a judgment is left out of the pool (2024-12: one of 294,060)
        log(f"questionnaire: {len(todo)} forms without a judgment leave the pool (give --reader-url to ask the reader): "
            + ", ".join(str(u["sk_id"]) for u in todo[:10]))
        return
    from messy_datetimes.rebuild.label import _pool
    done_n, failed = _pool(lambda u: {"sk_id": u["sk_id"], **purity.parse_questionnaire(
        reader.text(purity.questionnaire_request(u["example"])))}, todo, workers, str(dest), log, "questionnaire")
    if failed:
        log(f"questionnaire: {sum(failed.values())} forms failed ({dict(failed)}) and leave the pool; run again to "
            f"retry them")


def main(a) -> int:
    from messy_datetimes.rebuild import pool, purity
    from messy_datetimes.rebuild.reader import Reader
    paper = a.scan == "2024-12"
    scan, out = (released("scan", a.data) if paper else Path(a.scan)), Path(a.out)
    agg = scan / "agg"
    if a.extraction == "2024-12" or (paper and a.extraction is None):
        ext = released("purity", a.data)
        strings = released("strings", a.data)
    else:
        ext = Path(a.extraction) if a.extraction else None
        strings = ext / "distinct_strings.parquet" if ext else None
    judgments = a.judgments or ("2024-12" if paper else None)
    judgments = ",".join(str(released("judgments", a.data)) if j == "2024-12" else j
                         for j in judgments.split(",")) if judgments else None
    if not (agg / "new_units.jsonl").exists():
        raise SystemExit(f"{agg}: no aggregates; run `scan --out {scan}` (or --aggregate-only) first")
    newp, build, bronze = out / "newp", out / "build", out / "bronze"
    for d in (newp, build, bronze):
        d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(agg / "new_units.jsonl", newp / "new_units.jsonl")
    units = [json.loads(l) for l in open(newp / "new_units.jsonl", encoding="utf-8")]
    log(f"{len(units)} new forms")
    if not (newp / "new_rules_purity.jsonl").exists():
        _per_unit(_rate, units, a.procs, newp / "new_rules_purity.jsonl")
    if not (newp / "new_skeletons_v2.jsonl").exists():
        _per_unit(_skeleton, units, a.procs, newp / "new_skeletons_v2.jsonl")
    reader = Reader(a.reader_url, a.reader_model) if a.reader_url else None
    judge(units, newp, judgments, reader, a.workers)
    s = pool.build_pool(str(agg), str(newp), str(build), str(strings) if strings else None, str(ext) if ext else None,
                        a.procs)
    log("pool:", json.dumps(s["by_source"], default=int))
    fam = purity.families(str(build / "purity"))
    with open(build / "families_full.jsonl", "w", encoding="utf-8") as f:
        for r in fam.values():
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tc = pool.trim_canonical(str(build))
    log(f"canonical once trimmed: {tc['strings']} strings ({tc['records']:,.1f} records) leave the pool")
    clean = purity.clean_iso(str(build / "purity"))
    with open(build / "clean_iso_full.jsonl", "w", encoding="utf-8") as f:
        for r in clean:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    n = Counter(r["family"] for r in fam.values())
    log(f"families: {len(fam)} forms in {len(n)} families; {len(clean)} clean ISO control forms")
    b = pool.bronze_input(str(build), str(bronze))
    log(f"bronze input: {b['distinct_kept']} distinct strings ({b['ambiguous_rows']} order-ambiguous, "
        f"{b['sentinel_strings']} sentinel strings left out) -> {bronze / 'bronze_manifest.jsonl'}")
    return 0
