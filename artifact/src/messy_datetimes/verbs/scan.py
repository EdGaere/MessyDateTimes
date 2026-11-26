"""
scan: read the datetime values of a WDC schema.org release (section "Record filtering"): stream every class-specific N-Quads part,
classify every literal of the 78 date-typed properties, count every non-canonical form, keep exemplar rows of the forms
not already known, then sum the parts into the pool's inputs (OUT/agg). Resumable: a part with a counts file is done,
and a run repeats passes until every part has one (or --passes run out). Nothing of a part is kept on disk but its
counts and exemplar rows (the 2024-12 release: 10,488 parts, 1.7 TB read, 383 MB written).

    messy-datetimes scan --release 2024-12                      the paper's scan (known forms: the extraction's)
    messy-datetimes scan --release 2025-12 --out scan_2025/     a newer release: every form keeps its exemplars
    messy-datetimes scan --release 2024-12 --classes LakeBodyOfWater,Mountain --out test/
    messy-datetimes scan --out scan/ --aggregate-only           re-sum the parts already scanned

The WDC server allows one connection: one downloader, --workers parser processes. Outputs: OUT/counts/, OUT/occ/
(scan.py's layout), OUT/agg/ (known_full.json, new_forms.jsonl, new_units.jsonl, new_strings.tsv.gz, new_form_ids.tsv,
agg_summary.json, props_full.json). `pool --scan OUT` reads them.

The released 2024-12 known forms and registry hold only the forms that reach the pool (40,342 of the extraction's
109,488 forms, 104,376 of the scan's 296,838 sk_ids), so a scan of 2024-12 keeps every retained form's sk_id and
counts, and meets the discarded forms again as new forms, which have no judgment and leave the pool.
"""
import gzip
import random
import shutil
import sys
from pathlib import Path

EPILOG = __doc__.split("\n\n", 1)[1]
KNOWN_2024 = "wdc_2024-12_known_forms.jsonl.gz"      # release file: the extraction harvest's forms in the pool
REGISTRY_2024 = "wdc_2024-12_form_ids.tsv.gz"        # release file: the sk_ids of the 2024-12 scan's forms in the pool


def add_arguments(p):
    from messy_datetimes.tiers import add_data_argument
    p.add_argument("--release", default="2024-12", help="the WDC release (default 2024-12)")
    p.add_argument("--out", default="scan", help="output directory (default scan/)")
    p.add_argument("--workers", type=int, default=4, help="parser processes (default 4)")
    p.add_argument("--parts", help="file of Class:part lines to scan (default: every part of the release)")
    p.add_argument("--classes", help="comma-separated WDC classes to scan (default all)")
    p.add_argument("--known-forms", help="forms whose values are only counted: 'none', a JSONL file (skeleton, sk_id), "
                                         "or the default: the extraction's forms for 2024-12, none for other releases")
    p.add_argument("--registry", help="new_form_ids.tsv to start the sk_id registry from (default: the 2024-12 "
                                      "scan's for 2024-12, a new one otherwise)")
    p.add_argument("--cap", type=int, default=20, help="exemplar rows kept per new form and part (default 20)")
    p.add_argument("--passes", type=int, default=6, help="passes over the parts still missing (default 6)")
    p.add_argument("--min-free-gb", type=int, default=40, help="the downloader waits below this much free disk")
    p.add_argument("--procs", type=int, default=8, help="processes of the aggregation (default 8)")
    p.add_argument("--aggregate-only", action="store_true", help="skip the scan, only sum the parts in --out")
    p.add_argument("--no-aggregate", action="store_true", help="scan only")
    p.add_argument("--seed", type=int, default=20261018, help="seed of the parts' random order (default 20261018)")
    add_data_argument(p)


def log(*a):
    print(*a, flush=True, file=sys.stderr)


def main(a) -> int:
    from messy_datetimes.rebuild import aggregate, scan
    from messy_datetimes.tiers import fetch
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    paper = a.release == "2024-12"
    if not a.aggregate_only:
        if a.known_forms == "none" or (a.known_forms is None and not paper):
            known = None
        else:
            known = str(Path(a.known_forms).resolve()) if a.known_forms else str(fetch(KNOWN_2024, a.data))
        specs = [s.strip() for s in open(a.parts) if s.strip()] if a.parts else \
            scan.list_parts(a.release, set(a.classes.split(",")) if a.classes else None)
        if a.classes and a.parts:
            keep = set(a.classes.split(","))
            specs = [s for s in specs if s.split(":")[0] in keep]
        random.Random(a.seed).shuffle(specs)                 # spread the classes over the run
        cfg = {"base": scan.BASE.format(release=a.release), "known": known, "cap": a.cap}
        log(f"scan of WDC {a.release}: {len(specs)} parts, known forms {known or 'none'}, cap {a.cap}, "
            f"{a.workers} parsers -> {out}")
        left = len(specs)
        for k in range(1, a.passes + 1):
            log(f"pass {k}")
            left = scan.one_pass(out, a.workers, specs, cfg, a.min_free_gb, log)
            if left == 0:
                break
        log(f"scan: {len(specs) - left} of {len(specs)} parts done")
        if left:
            log("parts left: run the same command again to retry them")
    if a.no_aggregate:
        return 0
    agg = out / "agg"
    agg.mkdir(exist_ok=True)
    reg = agg / "new_form_ids.tsv"
    if not reg.exists() and (a.registry or paper):
        src = Path(a.registry) if a.registry else fetch(REGISTRY_2024, a.data)
        with (gzip.open(src, "rb") if str(src).endswith(".gz") else open(src, "rb")) as fi, open(reg, "wb") as fo:
            shutil.copyfileobj(fi, fo)
    s = aggregate.aggregate(str(out), str(agg), a.procs)
    aggregate.property_counts(str(out), str(agg / "props_full.json"), a.procs)
    log(f"aggregated {s['parts']} parts: {s['known_forms_seen']} known forms ({s['known_occ']:,} records), "
        f"{s['new_forms']} new forms ({s['new_occ']:,} records) -> {agg}")
    return 0
