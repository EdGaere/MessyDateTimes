"""
make_rebuild_candidates.py: the 2024-12 rebuild files the scan, pool and label verbs read, from the paper's scan,
extraction and pool (the authors' gpu02 copy). The release holds them after tools/filter_rebuild_files.py, which keeps
only the forms that reach the pool.

    python tools/make_rebuild_candidates.py <wdc_datetime_full dir> <out dir> <the paper's scan agg dir>
"""
import gzip, hashlib, io, json, os, shutil, sys, tarfile
import duckdb
F, OUT = sys.argv[1], sys.argv[2]            # /local/home/gaeree/data/wdc_datetime_full, out dir
SCAN_BUILD = sys.argv[3]                     # the paper's agg dir with props_full.json + the registry (copied here)
os.makedirs(OUT, exist_ok=True)
def gz(src, dest):
    with open(src, "rb") as fi, gzip.open(dest, "wb", compresslevel=9) as fo:
        shutil.copyfileobj(fi, fo)
gz(f"{F}/purity/skeletons.jsonl", f"{OUT}/wdc_2024-12_known_forms.jsonl.gz")
# the questionnaire's answers of every judged form, by skeleton
keys = ["canonical", "near_canonical", "context", "url_or_code", "multiple", "relative", "non_gregorian", "date", "has_time", "language"]
with gzip.open(f"{OUT}/wdc_2024-12_form_judgments.jsonl.gz", "wt", encoding="utf-8", compresslevel=9) as fo:
    for sk_file, j_file in ((f"{F}/full/final/build/purity/skeletons.jsonl", f"{F}/full/final/build/purity/gemma_purity.jsonl"),):
        form = {r["sk_id"]: r["skeleton"] for r in map(json.loads, open(sk_file, encoding="utf-8"))}
        for r in map(json.loads, open(j_file, encoding="utf-8")):
            fo.write(json.dumps({"sk_id": r["sk_id"], "skeleton": form[r["sk_id"]], **{k: r[k] for k in keys}}, ensure_ascii=False) + "\n")
# the extraction harvest's strings (the columns the pool reads) and its forms' purity files
duckdb.connect().execute(f"""COPY (SELECT value, n_occ, lang, dm_ambiguous FROM read_parquet('{F}/out/distinct_strings.parquet'))
    TO '{OUT}/wdc_2024-12_extraction_strings.parquet' (FORMAT parquet, COMPRESSION zstd)""")
def tar(dest, members):
    with tarfile.open(dest, "w:gz", compresslevel=9) as t:
        for arc, src in members:
            t.add(src, arcname=arc)
tar(f"{OUT}/wdc_2024-12_extraction_purity.tar.gz",
    [(n, f"{F}/full/ext_purity/{n}") for n in ("skeletons.jsonl", "skeletons_v2.jsonl", "gemma_purity.jsonl", "rules_purity.jsonl")])
agg = f"{F}/full/final/agg"
tar(f"{OUT}/wdc_2024-12_scan_aggregates.tar.gz",
    [(f"agg/{n}", f"{agg}/{n}") for n in ("known_full.json", "new_forms.jsonl", "new_strings.tsv.gz", "agg_summary.json")]
    + [("agg/new_units.jsonl", f"{F}/full/final/newp/new_units.jsonl"),
       ("agg/props_full.json", f"{SCAN_BUILD}/props_full.json"), ("agg/new_form_ids.tsv", f"{SCAN_BUILD}/new_form_ids.tsv")])
gz(f"{SCAN_BUILD}/new_form_ids.tsv", f"{OUT}/wdc_2024-12_form_ids.tsv.gz")
with open(f"{OUT}/SHA256SUMS", "w") as s:
    for n in sorted(os.listdir(OUT)):
        if n != "SHA256SUMS":
            p = f"{OUT}/{n}"
            s.write(f"{hashlib.sha256(open(p, 'rb').read()).hexdigest()}  {n}\n")
            print(f"{os.path.getsize(p):>12,d}  {n}")
