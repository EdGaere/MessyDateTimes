"""
rules.py: the rules over the readings (section "Labelling and validation") and the exclusions at scoring (section "Scoring"), as the paper's scorer
applies them. One function per rule; tests/test_rules.py holds an example of each, and tests/test_rules_equivalence.py
re-derives every bronze row's label source and exclusion from them.

Order of a reference (label.py, the scorer): the first reader's reading -> a second reading of the same string ->
midnight_offset_cut -> convention -> the hand check. A string then leaves the benchmark when it is unlabelled, a
sentinel, a placeholder, order-ambiguous or a canonical ISO control (exclusion).

    from messy_datetimes.rules import convention, exclusion
    convention("2024-10-24T10:00Z-5", "NONE")     # ("Z before an offset", "2024-10-24T10:00:00-05:00")
"""
import re
from datetime import datetime
from typing import Optional, Tuple

# ---- the string a system reads: the value without padding (make_samples_full.py PAD)
SPACE = r"[\t\n\f\r   -​ 　﻿]"
PAD = re.compile(rf"^(?:{SPACE}|\\[nrt])+|(?:{SPACE}|\\[nrt])+$")


def system_input(value: str) -> str:
    """
    :param value: the value as published, verbatim
    :return: the string a system reads: the value without spaces and literal \\n \\r \\t escapes at either end
    """
    return PAD.sub("", value)


# ---- the RFC 3339 rule: an offset belongs to a time of day
MIDNIGHT_OFFSET = re.compile(r"^(\d{4}-\d{2}-\d{2})T00:00(?::00(?:\.0+)?)?(?:Z|[+-]\d{2}:\d{2})$")


def no_clock(s: str) -> bool:
    """True for a string of at most three numbers, none longer than a year: a date, and no time written in digits"""
    numbers = re.findall(r"\d+", s)
    return len(numbers) <= 3 and all(len(n) <= 4 for n in numbers)


def midnight_offset_cut(s: str, label: str) -> Optional[str]:
    """
    :param s: the string as a system reads it
    :param label: its label
    :return: the date alone when the label gives a string with no clock time a midnight and an offset
        ("Sun, 29 Mar 2020GMT" -> 2020-03-29T00:00:00+00:00 -> 2020-03-29), else None
    """
    m = MIDNIGHT_OFFSET.match(label)
    return m.group(1) if m and no_clock(s) else None


# ---- the conventions of section "Labelling and validation" (Hard cases) that a rule on the string can apply
MONTH_FOR_MINUTES = re.compile(r"^(\d{4}-\d{2}-\d{2})[A-Z]{3,5}\d{2}:[^\d\s:]+$")
HOUR_TWICE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})T(\d{2})-(\d{2})-(\d{2})-(\d{2})$")
Z_OFFSET = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)s?Z([+-])(\d{1,2})(?::?(\d{2}))?$")
HYPHEN = re.compile(r"^(\d{4})-(\d{2})(\d{2})$")
DOUBLED_SIGN = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?)--(\d{1,2})(\d{2})$")
GREEK_AMPM = re.compile(r"(?<!\d)(\d{1,2}):(\d{2})(?::\d{2})?\s*(ΠΜ|ΜΜ)(?![^\W\d_])")
CZECH_MONTH = re.compile(r"(?i)(?<!\w)(čen|čec)(?!\w)")

# the release's names of the rules (label_source "rule:<name>")
RULE_NAME = {"midnight offset cut": "midnight_offset", "month for minutes": "month_for_minutes", "hour twice": "hour_twice",
             "Z before an offset": "z_offset", "hyphen missing": "hyphen", "doubled sign": "doubled_sign",
             "Greek AM/PM": "greek_ampm", "Czech month": "czech_month"}


def convention(s: str, answer: str) -> Optional[Tuple[str, str]]:
    """
    :param s: the string as a system reads it
    :param answer: its current label (ISO 8601 or NONE)
    :return: (convention, label) when a convention gives the string another label, else None
    """
    m = MONTH_FOR_MINUTES.match(s)                     # 2024-10-30CET00:Oct: a date and no time, the date alone
    if m:
        return None if answer == m.group(1) else ("month for minutes", m.group(1))
    m = HOUR_TWICE.match(s)                            # 2019-10-16T01-01-00-00: as written, with its -00 offset
    if m and m.group(4) == m.group(5) and not (m.group(5) == m.group(6) == m.group(7)):
        y, mo, d, h, mi, se, _ = m.groups()
        written = f"{y}-{int(mo):02d}-{int(d):02d}T{h}:{mi}:{se}"
        same = answer.startswith(written) and re.search(r"([+-]00:00|Z)$", answer)
        return None if same else ("hour twice", written + "+00:00")
    m = Z_OFFSET.match(s)                              # 2020-05-21T20:50:28Z+08:00: the smallest repair drops the Z
    if m:
        t = m.group(1) if m.group(1).count(":") == 2 else m.group(1) + ":00"
        want = f"{t}{m.group(2)}{int(m.group(3)):02d}:{m.group(4) or '00'}"
        return None if answer == want else ("Z before an offset", want)
    m = HYPHEN.match(s)                                # 2021-0420: year first, so year, month, day
    if m:
        try:
            datetime(*map(int, m.groups()))
        except ValueError:
            return None
        want = "-".join(m.groups())
        return None if answer == want else ("hyphen missing", want)
    m = DOUBLED_SIGN.match(s)                          # 22:03:00--700: one minus
    if m:
        t = m.group(1) if m.group(1).count(":") == 2 else m.group(1) + ":00"
        want = f"{t}-{int(m.group(2)):02d}:{m.group(3)}"
        return None if answer == want else ("doubled sign", want)
    m, t = GREEK_AMPM.search(s), re.search(r"T(\d{2}):\d{2}", answer)
    if m and t:                                        # ΠΜ (π.μ.) before noon, ΜΜ (μ.μ.) after
        want = int(m.group(1)) % 12 + (12 if m.group(3) == "ΜΜ" else 0)
        return None if int(t.group(1)) == want else ("Greek AM/PM", f"{answer[:t.start(1)]}{want:02d}{answer[t.end(1):]}")
    m = CZECH_MONTH.search(s)
    if m and re.match(r"^\d{4}-\d{2}-\d{2}", answer):  # čen June, čec July (červen, červenec)
        want = {"čen": 6, "čec": 7}[m.group(1).lower()]
        return None if int(answer[5:7]) == want else ("Czech month", f"{answer[:5]}{want:02d}{answer[7:]}")
    return None


# ---- exclusions at scoring
def impossible(a: str) -> bool:
    """True for a label that is no calendar date or clock time (2000-09-31, 2024-01-29T34:00:00)"""
    try:
        t = re.match(r"T(\d{2}):(\d{2}):(\d{2})", a[10:])
        datetime(int(a[:4]), int(a[5:7]), int(a[8:10]), *(int(x) for x in t.groups()) if t else ())
        return False
    except ValueError:
        return True


def placeholder(label: str) -> bool:
    """True for a label outside the comparator's years (-0001-11-30, five-digit years) or an impossible date"""
    return label != "NONE" and (not re.match(r"^\d{4}-", label) or impossible(label))


# all-numeric dates without a four-digit year: 24.3.15 is 2024-03-15 read year first and 2015-03-24 read day first
SHORT = re.compile(r"^(\d{1,2})([./-])(\d{1,2})\2(\d{2})(?=$|[ T,]\s*\d{1,2}[:.]\d{2})")


def ambiguous_order(s: str) -> bool:
    """True for a short all-numeric date with two or more valid readings among Y-M-D, D-M-Y and M-D-Y"""
    m = SHORT.match(s.strip())
    if not m:
        return False
    a, b, c = int(m.group(1)), int(m.group(3)), int(m.group(4))
    yy = lambda y: 2000 + y if y < 70 else 1900 + y
    valid = set()
    for y, mo, d in ((yy(a), b, c), (yy(c), b, a), (yy(c), a, b)):
        try:
            valid.add(datetime(y, mo, d))
        except ValueError:
            pass
    return len(valid) > 1


# three numbers written next to each other with only separators between them (09. 06. 2019, 06 09 2018, 20. 08. 24)
TRIPLE = re.compile(r"(?<![\d:.])(\d{1,4})[\s./-]+(\d{1,2})[\s./-]+(\d{1,4})(?![\d:])")
_WEEKDAY = None


def _weekday_names():
    """weekday names (wide, abbreviated) of common languages -> weekday index, for a weekday that settles the order"""
    from babel import Locale
    out = {}
    for lid in "en es pt fr de it ru nl pl tr cs sk hu ro bg uk el sv da fi nb hr sr sl id vi".split():
        days = Locale.parse(lid).days
        for ctx in ("format", "stand-alone"):
            for w in ("wide", "abbreviated"):
                for i, n in dict(days[ctx][w]).items():
                    out.setdefault(n.lower().strip("."), set()).add(i)
    return out


def ambiguous_triple(s: str) -> bool:
    """True for three numbers with two or more distinct valid dates as Y-M-D, D-M-Y and M-D-Y, unless a weekday of
    the string fits only one of them (Jue, 10/10/24) or a month marker precedes them (thg 10 05 2019)"""
    global _WEEKDAY
    m = TRIPLE.search(s)
    if not m or re.search(r"(thg|tháng|th)\.?\s*$", s[:m.start()], re.I):
        return False
    texts = m.groups()
    vals = [int(t) for t in texts]
    yy = lambda v: v if v >= 100 else (2000 + v if v < 70 else 1900 + v)
    dates = set()
    for yi, mi, di in ((0, 1, 2), (2, 1, 0), (2, 0, 1)):
        if len(texts[yi]) not in (2, 4) or len(texts[mi]) > 2 or len(texts[di]) > 2:
            continue
        try:
            dates.add(datetime(yy(vals[yi]), vals[mi], vals[di]))
        except ValueError:
            pass
    if len(dates) > 1:
        _WEEKDAY = _WEEKDAY or _weekday_names()
        days = set().union(*[_WEEKDAY.get(t.lower(), set()) for t in re.findall(r"[^\W\d_]{2,}", s)] or [set()])
        if days and sum(d.weekday() in days for d in dates) == 1:
            return False
    return len(dates) > 1


# sentinels: placeholder dates a format-level rule kept (1-1-1900 00:00:00, 1/1/0001, 12/31/9999, the Unix epoch)
CAND = re.compile(r"0000|0001|9999|1899|1900|1970")
PHP_ZERO = re.compile(r"(?:^|[\s/.,])-0001(?!\d)")
ZERO_DATE = re.compile(r"(?<!\d)0000-00-00")
SENTINEL_DAYS = {(1900, 1, 1), (1899, 12, 30), (1899, 12, 31), (1970, 1, 1)}
SENTINEL_DEFAULT = datetime(2000, 6, 15)             # a missing day or month must not fall on a sentinel by default


def is_sentinel(value: str) -> bool:
    """
    :param value: a trimmed benchmark string
    :return: True when the string stands for a sentinel date (year 1 or 9999, the PHP zero date, 0000-00-00,
        1 January 1900, 30/31 December 1899, 1 January 1970) rather than a real one
    """
    if not CAND.search(value):
        return False
    if PHP_ZERO.search(value) or ZERO_DATE.search(value):
        return True
    from dateutil import parser
    try:
        d = parser.parse(value, fuzzy=True, default=SENTINEL_DEFAULT)
    except (ValueError, OverflowError, TypeError):
        return False
    return d.year in (1, 9999) or (d.year, d.month, d.day) in SENTINEL_DAYS


CLEAN_ISO_FAMILY = "CLEAN ISO VARIANT (out of scope)"


def exclusion(s: str, label: Optional[str], family: str) -> Optional[str]:
    """
    :param s: the string as a system reads it
    :param label: its label, None when no reader could label it
    :param family: its family
    :return: why the string leaves the benchmark at scoring (unlabelled, sentinel, placeholder, order_ambiguous,
        clean_iso), or None when it is scored
    """
    if label is None:
        return "unlabelled"
    if is_sentinel(s):
        return "sentinel"
    if placeholder(label):
        return "placeholder"
    if ambiguous_order(s) or ambiguous_triple(s):
        return "order_ambiguous"
    if family == CLEAN_ISO_FAMILY:
        return "clean_iso"
    return None


# ---- the bare-time pre-filter of the cascade sections ("Cascades"; "A rule-based parser followed by a language model") (paper audit_20261120_second/a15_bare_time_filter.py, the same rule)
# a time of day: H:MM or H;MM (seconds, then a fraction, optional), H.MM when no third dotted group follows (01.10.2024
# is a date), HHh / H h, H before an AM/PM marker; a T before it; a numeric offset or Z right after it
_BARE_TIME = re.compile(r"T?\d{1,2}[:;]\d{2}(?::\d{2}(?:[.,]\d+)?)?|T?\d{1,2}\.\d{2}(?![.\d])|\d{1,2}\s?h(?:\s?\d{2})?\b"
                        r"|\d{1,2}(?=\s?(?:[AaPp]\.?\s?[Mm]\.?))")
_BARE_OFFSET = re.compile(r"(?<=\x00)\s?(?:Z|[+-]\d{1,2}(?::?\d{2}){0,2})(?!\d)")


def bare_time(s: str) -> bool:
    """
    :param s: the string a system reads
    :return: True when s holds a time of day and, once that time and an offset right after it are removed, no other
        digit (any script: \\d matches every decimal digit). The rule of the cascade's bare-time pre-filter: such a value
        holds no complete date, so the filter answers NONE without a model call
    """
    if not _BARE_TIME.search(s):
        return False
    rest = _BARE_OFFSET.sub(" ", _BARE_TIME.sub("\x00", s)).replace("\x00", " ")
    return not re.search(r"\d", rest)
