"""
compare: one answer against one reference, with the paper's comparator (section "Scoring"; messy_datetimes.comparator).

    messy-datetimes compare 2024-10-30 "2024-10-30 00:00"          correct
    messy-datetimes compare 2022-01-11T23:21:22+05:30 2022-01-11T17:51:22Z --details
    messy-datetimes compare NONE ""                                 correct (no answer to a value with no complete date)

Exit code 0 when the answer is correct, 1 when it is wrong, 2 on an invalid reference.
"""
import json
import sys

from messy_datetimes.comparator import compare_details

EPILOG = __doc__.split("\n\n", 1)[1]


def add_arguments(p):
    p.add_argument("reference", help="the label: an ISO 8601 datetime, or NONE")
    p.add_argument("answer", nargs="?", help="the system's answer, free text; omitted = no answer")
    p.add_argument("--details", action="store_true", help="print the candidates found and the one that matched")


def main(a) -> int:
    try:
        ok, details = compare_details(a.reference, a.answer)
    except (ValueError, TypeError) as e:
        print(f"invalid reference: {e}", file=sys.stderr)
        return 2
    print("correct" if ok else "wrong")
    if a.details:
        print(json.dumps(details, ensure_ascii=False, default=str, indent=1))
    return 0 if ok else 1
