"""
pool.py: the pool (Section 3.1, "Benchmark pool") and the bronze reader input. The paper's full/build_pool.py and
full/bronze/build_bronze_pool.py, unchanged in what they compute, with the extraction harvest optional.

Every string of the pool weighs records of the scan. A form's records come from the scan, every N-Quad counted; the
strings inside a form keep their relative weights from where they were seen (the extraction harvest for a form the scan
only counted, the scan's exemplar rows for a new form), scaled so a form's strings sum to its records:

    n_occ(s) = n_src(s) * records(form) / n_src(form)     (n_src(form) over all its strings, dm_ambiguous included)

kept fractional. A known form the scan never met has no records and leaves the pool. A new string gets its dm_ambiguous
flag from dtlex, as the extraction's features stage gave the extraction's.

    build_pool(...)     pool_full.parquet (value, sk_id, n_occ, n_src, lang, dm_ambiguous, source ext | scan),
                        purity/ (skeletons, skeletons_v2, gemma_purity, rules_purity: the known forms with records, then
                        the new forms), pool_summary.json
    bronze_input(...)   bronze_manifest.jsonl: every distinct string of the retained forms outside dm_ambiguous and the
                        sentinels, by records (ties by value): row_id (b + BLAKE2b-64 of the value), input, lang,
                        sk_id, n_occ, family, source

The canonical filter on the string a system reads (the paper's purity/bench/trimmed_canonical.py and
full/trim_canonical.py): the scan's canonical filter reads the value as published, so a canonical value with padding
(" 2019", "2024-07 ") passes it and would reach the systems, trimmed, as a canonical string. purity.families leaves out
the form that is canonical whatever its digits, the year alone (canonical_form); trim_canonical(...) takes the other
such strings out of pool_full.parquet, and bronze_input never lists one.
"""
import gzip
import hashlib
import json
import re
from multiprocessing import Pool
from os import makedirs, path

from messy_datetimes.rebuild.dtlex import CANON, _valid
from messy_datetimes.rules import is_sentinel, system_input

SPACE = r"[\s\x{00A0}\x{2000}-\x{200B}\x{202F}\x{3000}\x{FEFF}]"
PAD = rf"^({SPACE}|\\[nrt])+|({SPACE}|\\[nrt])+$"            # RE2 (DuckDB) syntax of rules.PAD
UNESC = re.compile(r"\\(.)")
UNESC_MAP = {"t": "\t", "n": "\n", "r": "\r", "\\": "\\"}
_F = None


def is_trimmed_canonical(value: str) -> bool:
    """
    :param value: a value as published, or already trimmed
    :return: True when the string a system reads (the value without its padding) is canonical ISO 8601, by the scan's
        own test (dtlex.classify)
    """
    m = CANON.fullmatch(system_input(value))
    return m is not None and _valid(m)


def canonical_form(form: str) -> bool:
    """
    :param form: a digit-masked form (of trimmed values)
    :return: True when every string of the form is canonical ISO 8601: the year alone (any four digits are a year; a
        month, a day or a time can be out of range, so no longer form qualifies as a whole)
    """
    return form == "9999"


def trim_canonical(build: str) -> dict:
    """
    Takes the strings that are canonical once trimmed out of pool_full.parquet: those of the retained forms
    (families_full.jsonl) and of the year-alone form. The other strings keep their records, so a form that loses
    strings loses their records.

    :param build: the build directory (pool_full.parquet, families_full.jsonl, purity/skeletons.jsonl)
    :return: {"strings", "records", "outside_ambiguous"} of what left (also trimmed_canonical.json)
    """
    import pyarrow as pa
    import pyarrow.parquet as pq
    forms = {r["sk_id"] for r in map(json.loads, open(path.join(build, "families_full.jsonl"), encoding="utf-8"))}
    forms |= {r["sk_id"] for r in _jsonl(path.join(build, "purity"), "skeletons.jsonl") if canonical_form(r["skeleton"])}
    f = path.join(build, "pool_full.parquet")
    t = pq.read_table(f)
    gone = [sk in forms and is_trimmed_canonical(v) for v, sk in zip(t["value"].to_pylist(), t["sk_id"].to_pylist())]
    out = t.filter(pa.array([not g for g in gone]))
    left = t.filter(pa.array(gone)).to_pylist()
    summary = {"strings": len(left), "records": sum(r["n_occ"] for r in left),
               "outside_ambiguous": sum(r["n_occ"] for r in left if not r["dm_ambiguous"])}
    pq.write_table(out, f)
    json.dump(summary, open(path.join(build, "trimmed_canonical.json"), "w"), indent=1)
    return summary


def unescape(v: str) -> str:
    """a value escaped as the extraction's (\\t \\n \\r \\\\) back to its characters (merge.py)"""
    return UNESC.sub(lambda m: UNESC_MAP.get(m.group(1), m.group(1)), v)


def _init():
    global _F
    from messy_datetimes.rebuild.dtlex import Featurizer
    _F = Featurizer()


def _amb(batch):
    out = []
    for v, lang in batch:
        num = _F.features(unescape(v), lang)["num"] or {}
        out.append(bool(num.get("ambiguous")))
    return out


def _jsonl(d, n):
    return [json.loads(l) for l in open(path.join(d, n), encoding="utf-8")]


def build_pool(agg: str, new_purity: str, out: str, extraction_parquet: str = None, extraction_purity: str = None,
               procs: int = 24) -> dict:
    """
    :param agg: the aggregates (aggregate.py): known_full.json, new_forms.jsonl, new_strings.tsv.gz
    :param new_purity: new_units.jsonl, new_skeletons_v2.jsonl, new_gemma_purity.jsonl, new_rules_purity.jsonl
    :param out: the build directory
    :param extraction_parquet: the extraction harvest's distinct strings (value, n_occ, lang, dm_ambiguous), the
        strings of the known forms; None when the scan knew no forms
    :param extraction_purity: the known forms' purity files (skeletons, skeletons_v2, gemma_purity, rules_purity)
    :param procs: processes of the dm_ambiguous features
    :return: the summary (also pool_summary.json)
    """
    import duckdb
    import pyarrow as pa
    makedirs(path.join(out, "purity"), exist_ok=True)
    known = {int(k): v["occ"] for k, v in json.load(open(path.join(agg, "known_full.json"))).items()}
    if known and not (extraction_parquet and extraction_purity):
        raise SystemExit("the scan counted known forms: their strings need the extraction harvest (--extraction)")
    new_forms = {r["sk_id"]: r for r in map(json.loads, open(path.join(agg, "new_forms.jsonl"), encoding="utf-8"))}
    ext_sk = _jsonl(extraction_purity, "skeletons.jsonl") if extraction_purity else []
    con = duckdb.connect()
    con.execute("CREATE TABLE sk (form VARCHAR, sk_id BIGINT)")
    con.execute("CREATE TABLE rec (sk_id BIGINT, records BIGINT)")
    if ext_sk:
        con.execute("INSERT INTO sk SELECT * FROM (VALUES " + ",".join("(?, ?)" for _ in ext_sk) + ") t(form, sk_id)",
                    [x for r in ext_sk for x in (r["skeleton"], r["sk_id"])])
    if known:
        con.execute("INSERT INTO rec SELECT * FROM (VALUES " + ",".join("(?, ?)" for _ in known) + ") t(sk_id, records)",
                    [x for kv in known.items() for x in kv])
    if extraction_parquet:
        # the extraction strings, joined to their form exactly as make_skeletons.py masked them
        con.execute(f"""
            CREATE TABLE ext AS
            SELECT s.value, sk.sk_id, s.n_occ AS n_src, coalesce(s.lang, '') AS lang,
                   coalesce(s.dm_ambiguous, false) AS dm_ambiguous
            FROM read_parquet('{extraction_parquet}') s
            JOIN sk ON sk.form = regexp_replace(regexp_replace(s.value, $pad, '', 'g'), '[0-9]', '9', 'g')""", {"pad": PAD})
    else:
        con.execute("CREATE TABLE ext (value VARCHAR, sk_id BIGINT, n_src BIGINT, lang VARCHAR, dm_ambiguous BOOLEAN)")
    con.execute("""
        CREATE TABLE ext_w AS
        SELECT e.*, (e.n_src * r.records / sum(e.n_src) OVER (PARTITION BY e.sk_id))::DOUBLE AS n_occ
        FROM ext e JOIN rec r USING (sk_id)""")
    # the new forms' exemplar strings
    rows = []
    with gzip.open(path.join(agg, "new_strings.tsv.gz"), "rt", encoding="utf-8") as f:
        next(f)
        for line in f:
            v, sk, n, lang, _ = line.rstrip("\n").split("\t")
            if int(sk) in new_forms:
                rows.append((v, int(sk), int(n), lang))
    batches = [[(v, lang) for v, _, _, lang in rows[i:i + 5000]] for i in range(0, len(rows), 5000)]
    with Pool(procs, initializer=_init) as p:
        amb = [a for b in p.map(_amb, batches) for a in b]
    tot = {}
    for _, sk, n, _ in rows:
        tot[sk] = tot.get(sk, 0) + n
    new_t = pa.table({
        "value": pa.array([r[0] for r in rows], pa.string()), "sk_id": pa.array([r[1] for r in rows], pa.int64()),
        "n_occ": pa.array([r[2] * new_forms[r[1]]["n_occ"] / tot[r[1]] for r in rows], pa.float64()),
        "n_src": pa.array([r[2] for r in rows], pa.int64()), "lang": pa.array([r[3] for r in rows], pa.string()),
        "dm_ambiguous": pa.array(amb, pa.bool_())})
    con.register("new_t", new_t)
    con.execute(f"""
        COPY (SELECT value, sk_id, n_occ, n_src, lang, dm_ambiguous, 'ext' AS source FROM ext_w
              UNION ALL
              SELECT value, sk_id, n_occ, n_src, lang, dm_ambiguous, 'scan' AS source FROM new_t)
        TO '{path.join(out, "pool_full.parquet")}' (FORMAT parquet)""")
    # purity inputs: known forms with records (n_occ = records), then the new forms
    keep = set(known)
    with open(path.join(out, "purity", "skeletons.jsonl"), "w", encoding="utf-8") as f:
        for r in ext_sk:
            if r["sk_id"] in keep:
                f.write(json.dumps({**r, "n_occ": known[r["sk_id"]], "n_occ_extraction": r["n_occ"]}, ensure_ascii=False) + "\n")
        for r in _jsonl(new_purity, "new_units.jsonl"):
            if r["sk_id"] in new_forms:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    for name, newname in (("skeletons_v2.jsonl", "new_skeletons_v2.jsonl"), ("gemma_purity.jsonl", "new_gemma_purity.jsonl"),
                          ("rules_purity.jsonl", "new_rules_purity.jsonl")):
        with open(path.join(out, "purity", name), "w", encoding="utf-8") as f:
            if extraction_purity:
                for r in _jsonl(extraction_purity, name):
                    if r["sk_id"] in keep:
                        f.write(json.dumps(r, ensure_ascii=False) + "\n")
            for r in _jsonl(new_purity, newname):
                if r["sk_id"] in new_forms:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
    s = con.execute(f"""SELECT source, count(*), sum(n_occ), sum(n_occ) FILTER (WHERE dm_ambiguous), count(DISTINCT sk_id)
                        FROM read_parquet('{path.join(out, "pool_full.parquet")}') GROUP BY 1 ORDER BY 1""").fetchall()
    summary = {"by_source": {r[0]: {"strings": r[1], "records": int(r[2]), "records_dm_ambiguous": int(r[3] or 0), "forms": r[4]}
                             for r in s},
               "extraction_forms": len(ext_sk), "extraction_forms_with_records": len(keep & {r["sk_id"] for r in ext_sk}),
               "extraction_strings_without_records": con.execute(
                   "SELECT count(*), sum(n_src) FROM ext WHERE sk_id NOT IN (SELECT sk_id FROM rec)").fetchone(),
               "new_forms": len(new_forms)}
    json.dump(summary, open(path.join(out, "pool_summary.json"), "w"), indent=1, default=int)
    return summary


def string_id(value: str) -> str:
    """the bronze row id: b + the 8-byte BLAKE2b hash of the verbatim value, hex; the same in every tier"""
    return "b" + hashlib.blake2b(value.encode(), digest_size=8).hexdigest()


def bronze_input(build: str, out: str) -> dict:
    """
    :param build: the build directory (pool_full.parquet, families_full.jsonl)
    :param out: where bronze_manifest.jsonl goes
    :return: the counts (also bronze_summary.json)

    The sentinel rule reads the string a system reads (the value without padding): the paper's build_bronze_pool.py
    read the raw value, and finalize_bronze.py then dropped the two padded epoch dates it let through.
    """
    import pyarrow.parquet as pq
    makedirs(out, exist_ok=True)
    fam = {r["sk_id"]: r["family"] for r in map(json.loads, open(path.join(build, "families_full.jsonl"), encoding="utf-8"))}
    t = pq.read_table(path.join(build, "pool_full.parquet")).to_pylist()
    keep, sent, n_amb, n_form, n_canon = [], 0, 0, 0, 0
    for r in t:
        if r["sk_id"] not in fam:
            n_form += 1; continue
        if is_trimmed_canonical(r["value"]):                    # canonical once trimmed: not a messy string
            n_canon += 1; continue
        if r["dm_ambiguous"]:
            n_amb += 1; continue
        if is_sentinel(system_input(r["value"])):
            sent += 1; continue
        keep.append(r)
    vals = {}
    for r in keep:   # distinct by value (pool_full is distinct by value already; guard)
        v = r["value"]
        if v in vals:
            vals[v]["n_occ"] += r["n_occ"]
        else:
            vals[v] = r
    rows = sorted(vals.values(), key=lambda r: (-r["n_occ"], r["value"]))   # ties by value: every rebuild in one order
    with open(path.join(out, "bronze_manifest.jsonl"), "w", encoding="utf-8") as m:
        for r in rows:
            m.write(json.dumps({"row_id": string_id(r["value"]), "input": r["value"], "lang": r["lang"] or "",
                                "sk_id": r["sk_id"], "n_occ": r["n_occ"], "family": fam[r["sk_id"]], "source": r["source"]},
                               ensure_ascii=False) + "\n")
    summary = {"distinct_kept": len(vals), "sentinel_strings": sent, "ambiguous_rows": n_amb, "rows_not_retained_form": n_form,
               "canonical_once_trimmed": n_canon}
    json.dump(summary, open(path.join(out, "bronze_summary.json"), "w"), indent=1)
    return summary
