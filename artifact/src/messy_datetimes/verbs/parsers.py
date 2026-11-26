"""
parsers: the 27 parser configurations of the paper (section "Rule-based parsers") and their settings, as run.

    messy-datetimes parsers                              one line per configuration
    messy-datetimes parsers --show dateparser-strict     the call, options, version and setup notes of one
    messy-datetimes parsers --show duckdb                a library name shows its default configuration
    messy-datetimes parsers --json                       the whole registry (registry/parsers.json)
"""
import json

from messy_datetimes.registry import load

EPILOG = __doc__.split("\n\n", 1)[1]


def add_arguments(p):
    p.add_argument("--show", metavar="CONFIG", help="one configuration (or a library name: its default configuration)")
    p.add_argument("--json", action="store_true", help="print JSON")


def resolve(name: str, registry=None) -> dict:
    """:param name: a configuration (dateparser-strict) or a library (dateparser); :return: its registry entry"""
    r = registry or load("parsers")
    by = {c["name"]: c for c in r["configurations"]}
    key = name.strip().lower()
    key = r["defaults"].get(key, key)
    if key not in by:
        raise SystemExit(f"unknown parser configuration '{name}'; one of: {', '.join(by)}")
    return by[key]


def main(a) -> int:
    r = load("parsers")
    if a.show:
        c = resolve(a.show, r)
        if a.json:
            print(json.dumps(c, ensure_ascii=False, indent=1))
            return 0
        print(f"{c['name']}  ({c['label']})")
        print(f"  library   {c['library']} {c['version']}")
        print(f"  runtime   {c['runtime']}: {c['interpreter']}")
        print(f"  call      {c['call']}")
        for k, v in c["options"].items():
            if k == "formats":
                print(f"  formats   {len(v)}:")
                for f in v:
                    print(f"              {f}")
            else:
                print(f"  option    {k} = {v}")
        if c["answers_in_local_time"]:
            print("  local     answers in the machine's local time; run records the zone, score re-attaches it")
        for n in c["notes"]:
            print(f"  note      {n}")
        print(f"  run       messy-datetimes run --system {c['name']} --tier silver")
        return 0
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    print(r["about"])
    print(f"\n{'configuration':28s} {'runtime':10s} label")
    for c in r["configurations"]:
        print(f"{c['name']:28s} {c['runtime']:10s} {c['label']}")
    p = r["paper_run"]
    print(f"\nPaper's runs: reference time {p['reference_time']}; TZ {p['timezone']}.")
    print("Details: messy-datetimes parsers --show <configuration>")
    return 0
