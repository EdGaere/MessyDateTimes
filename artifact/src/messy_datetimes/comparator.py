"""
comparator.py: the paper's comparator (section "Scoring"), one answer against one reference.

Every ISO 8601 sequence in the answer is a candidate, and the answer is correct when any candidate matches the reference
on every component the reference carries:

* year, month, day, hour, minute, second: always compared; a date-only reference is midnight, and a missing time part
  of a candidate counts as zero
* the fraction of a second: compared only if the reference shows one, and then exactly as displayed (".72" accepts
  ".720000", not ".721")
* the UTC offset: if the reference has one, a candidate needs one too and both are compared as instants
  ("23:21:22+05:30" equals "17:51:22Z"), so an answer that drops the zone is wrong; a reference without a zone ignores
  a candidate's offset (wall clock)
* NONE, the reference of a value that holds no complete date: correct only if the answer holds no ISO 8601 sequence
  (no answer at all counts as none)

A candidate that is no possible datetime (hour 24, 30 February) is skipped. The year may sit inside a longer digit run
("02025-01-01"), and an offset is accepted only after a time of day.

This is the method iso8601-regex-n-tz of the authors' evaluation code (serentec/utils/comparator.py), taken out with
its tests (tests/test_comparator.py); tests/test_comparator_equivalence.py checks the two agree on every answer the
paper scored.

    from messy_datetimes.comparator import compare
    compare("2024-10-30", "2024-10-30 00:00")          # True
"""
from datetime import datetime, timedelta
from re import compile
from typing import Dict, Optional, Tuple

NONE = "NONE"

# a candidate: date, then optionally a time, a fraction and an offset that is not the start of more digits
CANDIDATE = compile(r"\d{4}-\d{1,2}-\d{1,2}(?:[T ]\d{1,2}(?::\d{1,2}){0,2}(?:[.,]\d+)?(?: ?(?:Z|[+-]\d{2}(?::?\d{2})?)(?![\d:]))?)?")
COMPONENTS = compile(r"(?P<year>\d{4})-(?P<month>\d{1,2})-(?P<day>\d{1,2})(?:[T ](?P<hour>\d{1,2})(?::(?P<minute>\d{1,2}))?"
                     r"(?::(?P<second>\d{1,2}))?(?:[.,](?P<fraction>\d+))?(?: ?(?P<offset>Z|[+-]\d{2}(?::?\d{2})?))?)?")


def components(iso8601: str, whole: bool = False) -> Optional[Dict]:
    """
    :param iso8601: a reference (whole=True) or a candidate found in an answer (whole=False: a leading sequence)
    :param whole: require the whole string to be one ISO 8601 sequence
    :return: None if the string holds no ISO 8601 sequence, else {"datetime": naive datetime, "offset": timedelta or
        None, "fraction_digits": digits written after the seconds}; raises ValueError on an impossible datetime
    """
    if not isinstance(iso8601, str):
        raise TypeError(f"expected a string, got {type(iso8601).__name__}")
    m = COMPONENTS.fullmatch(iso8601) if whole else COMPONENTS.match(iso8601)
    if m is None:
        return None
    g = m.groupdict()
    fraction = g["fraction"] or ""
    offset = None
    if g["offset"] is not None:
        if g["offset"] == "Z":
            offset = timedelta(0)
        else:
            sign = -1 if g["offset"][0] == "-" else 1
            digits = g["offset"][1:].replace(":", "")
            offset = sign * timedelta(hours=int(digits[0:2]), minutes=int(digits[2:4] or 0))
    dt = datetime(int(g["year"]), int(g["month"]), int(g["day"]), int(g["hour"] or 0), int(g["minute"] or 0),
                  int(g["second"] or 0), int(fraction[:6].ljust(6, "0")) if fraction else 0)
    return {"datetime": dt, "offset": offset, "fraction_digits": len(fraction)}


def compare_details(reference: str, answer: Optional[str]) -> Tuple[bool, Dict]:
    """
    :param reference: the label: an ISO 8601 string, or NONE
    :param answer: a system's answer, free text holding zero or more ISO 8601 sequences, or None for no answer
    :return: (correct, details): the candidates, those skipped as impossible, and the one that matched
    """
    if not isinstance(reference, str):
        raise TypeError(f"the reference must be a string, got {type(reference).__name__}")
    if answer is not None and not isinstance(answer, str):
        raise TypeError(f"the answer must be a string or None, got {type(answer).__name__}")
    found = [] if answer is None else CANDIDATE.findall(answer)
    details = {"num_matches": len(found), "matches": found, "invalid": [], "lhs": reference, "rhs": None}
    if reference == NONE:
        return len(found) == 0, details
    target = components(reference, whole=True)
    if target is None:
        raise ValueError(f"target '{reference}' is not an ISO-8601 string")

    def truncate(dt: datetime) -> datetime:
        return dt if target["fraction_digits"] else dt.replace(microsecond=0)

    for match in found:
        try:
            c = components(match)
        except ValueError as e:
            details["invalid"].append(f"{match} : {e}")
            continue
        if target["offset"] is None:                 # wall clock; the candidate's offset is ignored
            ok = truncate(c["datetime"]) == truncate(target["datetime"])
        elif c["offset"] is None:                    # the reference is an instant, the candidate has lost it
            ok = False
        else:                                        # both aware: the same instant
            ok = truncate(target["datetime"]) - target["offset"] == truncate(c["datetime"]) - c["offset"]
        if ok:
            details["rhs"] = match
            return True, details
    return False, details


def compare(reference: str, answer: Optional[str]) -> bool:
    """
    :param reference: the label: an ISO 8601 string, or NONE
    :param answer: a system's answer, or None for no answer
    :return: True when the answer is correct under the paper's comparator
    """
    return compare_details(reference, answer)[0]
