"""
label: label a tier (section "Labelling and validation"): the reader on every string, format repair and a verbatim re-reading of its failures,
the second reader on the strings still unlabelled, then the RFC 3339 midnight-offset rule, the conventions of
section "Labelling and validation" and the exclusions at scoring. Writes the tier in the release's layout, so `score` and `sample` read it.

    messy-datetimes label --tier pool/ --reader-url http://127.0.0.1:8000/v1        a new pool's bronze tier
    messy-datetimes label --tier bronze --reader-url URL --keep-labels-from silver   relabel, keeping the checked labels
    messy-datetimes label --tier my_sample.jsonl.gz --reader-url URL --second-reader none
    messy-datetimes label --tier pool/ --out label/ --first-readings 2024-12 --raw-readings 2024-12 \\
        --second-readings 2024-12 --keep-labels-from silver --labels-by-input 2024-12
                                                       the paper's bronze, replayed from its recorded readings

The reader is any OpenAI-compatible endpoint serving the paper's reader (Gemma 4 31B, vLLM, temperature 0); the second
reader (Claude Opus 5.5, effort low) needs ANTHROPIC_API_KEY. Every stage keeps its file in --out and a run resumes
where it stopped; recorded readings can be given instead of an endpoint (--first-readings, --raw-readings,
--second-readings: the JSONL the stages write; 2024-12 = the paper's bronze reader outputs, files of the release).

A tier is a pool directory (pool --out: its bronze/bronze_manifest.jsonl), a manifest, gold, silver, bronze, or a file
in the tiers' layout. The reader reads the value verbatim for a pool and for bronze (as the paper's bronze readers did)
and the string a system reads otherwise (as the sample's readers did); --read overrides it.
"""
import json
import sys
from pathlib import Path

EPILOG = __doc__.split("\n\n", 1)[1]
BY_INPUT_2024 = "wdc_2024-12_sample_readings_by_input.jsonl.gz"     # release file: the sample rounds' readings
READINGS_2024 = {"first": "wdc_2024-12_bronze_first_readings.jsonl.gz",  # release files: the paper's bronze readings
                 "raw": "wdc_2024-12_bronze_raw_readings.jsonl.gz",
                 "second": "wdc_2024-12_bronze_second_readings.jsonl.gz"}


def add_arguments(p):
    from messy_datetimes.tiers import add_data_argument
    p.add_argument("--tier", required=True, help="pool directory, manifest, gold, silver, bronze or a tier file")
    p.add_argument("--reader-url", help="the reader's OpenAI-compatible endpoint (http://host:port/v1)")
    p.add_argument("--reader-model", default="gemma-4-31B-it", help="the served reader model (default gemma-4-31B-it)")
    p.add_argument("--second-reader", default="claude-opus-5-5",
                   help="the second reader on the strings left unlabelled, or none (default claude-opus-5-5)")
    p.add_argument("--second-on", choices=["unlabelled", "uncertain"], default="unlabelled",
                   help="the second reader's strings: those left unlabelled (the bronze procedure, default), or also "
                        "the readings flagged as guessed, whose label it then gives")
    p.add_argument("--keep-labels-from", help="comma-separated tiers whose labels stand for their strings (e.g. silver)")
    p.add_argument("--labels-by-input", help="JSONL files of {input, label, source: claude | hand}: second readings and "
                                             "hand checks that stand for every string read the same; 2024-12 = the "
                                             "paper's sample rounds (3,370 second readings, 8 hand checks)")
    p.add_argument("--out", default="label", help="work directory and output (default label/)")
    p.add_argument("--name", help="the tier's name: OUT/messy_datetimes_<name>.jsonl.gz (default from --tier)")
    p.add_argument("--read", choices=["value", "input"], help="what the reader reads (default: see above)")
    p.add_argument("--workers", type=int, default=48, help="concurrent reader requests (default 48)")
    p.add_argument("--passes", type=int, default=8, help="passes of the reader over its failures (default 8)")
    p.add_argument("--first-readings", help="comma-separated recorded first readings to start from (2024-12: the "
                                            "paper's bronze readings)")
    p.add_argument("--raw-readings", help="recorded verbatim re-readings to start from (2024-12: the paper's)")
    p.add_argument("--second-readings", help="recorded second readings to start from (2024-12: the paper's)")
    add_data_argument(p)


def log(*a):
    print(*a, flush=True, file=sys.stderr)


def load_rows(tier: str, data: str, read: str):
    """the tier's strings as label rows: row_id, value, input (what the reader reads), lang, sk_id, n_occ, family"""
    from messy_datetimes.tiers import TIERS, read_jsonl, read_tier
    p = Path(tier)
    manifest = p / "bronze" / "bronze_manifest.jsonl" if p.is_dir() else p if p.name.endswith("manifest.jsonl") else None
    rows = []
    if manifest is not None:
        for r in read_jsonl(manifest):          # the pool's reader input: input is the verbatim value
            rows.append({"row_id": r["row_id"], "value": r["input"], "input": r["input"], "lang": r.get("lang") or "",
                         "sk_id": r["sk_id"], "n_occ": r["n_occ"], "family": r["family"]})
        default_read = "value"
    else:
        for r in read_tier(tier, data):
            rows.append({"row_id": r["id"], "value": r["value"], "input": r["input"], "lang": r.get("language") or "",
                         "sk_id": r["pattern_id"], "n_occ": r["records"], "family": r["family"]})
        default_read = "value" if tier == "bronze" else "input"
    if (read or default_read) == "value":
        for r in rows:
            r["input"] = r["value"]
    name = tier if tier in TIERS else ("bronze" if manifest is not None else p.name.split(".")[0])
    return rows, name


def main(a) -> int:
    from messy_datetimes.rebuild import label
    from messy_datetimes.rebuild.reader import Reader, SecondReader
    from messy_datetimes.tiers import fetch, read_jsonl, read_tier
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows, name = load_rows(a.tier, a.data, a.read)
    name = a.name or name
    log(f"label {a.tier}: {len(rows)} strings -> {out}")
    work = label.Work(str(out))
    for stage, files, dest in (("first", a.first_readings, work.first), ("raw", a.raw_readings, work.raw),
                               ("second", a.second_readings, work.second)):
        if files:
            files = [fetch(READINGS_2024[stage], a.data) if f == "2024-12" else Path(f) for f in files.split(",")]
            log(f"seeded {label.seed(files, dest)} recorded rows into {Path(dest).name}")
    reader = Reader(a.reader_url, a.reader_model) if a.reader_url else None
    first = label.first_reading(rows, work, reader, a.workers, a.passes, log)
    if work.conflicts:
        log(f"first reading: {work.conflicts} repeated readings disagree with the first one (the first stands)")
    raw = label.raw_reading(rows, work, reader, a.workers, log)
    unlabelled = label.unlabelled_after_rescue(rows, first, raw)
    if a.second_on == "uncertain":
        unlabelled.update(label.uncertain_readings(rows, first))
    second = {}
    if unlabelled:
        sr = SecondReader(a.second_reader) if a.second_reader != "none" and not a.second_readings else None
        second = label.second_reading(unlabelled, work, sr, a.workers, log)
        if sr is None and any(rid not in second for rid in unlabelled):
            log(f"{sum(rid not in second for rid in unlabelled)} strings have no second reading (no second reader)")
    reading = label.statuses(rows, first, raw, second)
    kept, tasks = {}, {}
    for t in (a.keep_labels_from.split(",") if a.keep_labels_from else []):
        for r in read_tier(t, a.data):
            kept.setdefault(r["value"], r)
            if r.get("task"):
                tasks.setdefault(r["family"], r["task"])
    extra = {}
    for f in (a.labels_by_input.split(",") if a.labels_by_input else []):
        f = fetch(BY_INPUT_2024, a.data) if f == "2024-12" else Path(f)
        for r in read_jsonl(f):
            if r["source"] == "hand" or extra.get(r["input"], (None, None))[1] != "hand":
                extra[r["input"]] = (r["label"], r["source"])
    dest = out / f"messy_datetimes_{name}.jsonl.gz"
    sources = label.write_tier(label.tier_rows(rows, reading, kept, tasks, label.source_names(a.reader_model), extra),
                               str(dest))
    status = {}
    for x in reading.values():
        status[x["status"]] = status.get(x["status"], 0) + 1
    summary = {"strings": len(rows), "by_status": status, "label_source": {str(k): v for k, v in sources.items()},
               "reader": a.reader_model, "second_reader": a.second_reader, "kept_from": a.keep_labels_from}
    json.dump(summary, open(out / f"messy_datetimes_{name}_summary.json", "w"), indent=1)
    log(json.dumps(summary))
    log(f"-> {dest}")
    return 0
