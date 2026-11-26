"""
hard_cases.py: the hard cases of section "Labelling and validation", the values whose label rests on a convention: one detector per
pattern met in the hand check, each a rule on the string a system reads. The paper's full/bronze/hard_cases.py
without its counting pass; a tier row's hard_case is the key of the first pattern that matches.
"""
import re


def no_clock(s):
    """at most three numbers, none longer than a year: a date, and no time written in digits"""
    numbers = re.findall(r"\d+", s)
    return len(numbers) <= 3 and all(len(n) <= 4 for n in numbers)


def hour_twice(s):
    """the hour printed twice (T09-09-00-00) where the two readings, as written and by the template, differ"""
    m = re.match(r"^\d{4}-\d{1,2}-\d{1,2}T(\d{2})-(\d{2})-(\d{2})-(\d{2})$", s)
    return bool(m) and m.group(1) == m.group(2) and not (m.group(2) == m.group(3) == m.group(4))


# (key, case, example, label); the table shows the five largest by records and folds the rest into one "other" row
PATTERNS = [
    ("hour_twice", "Hour printed twice", "2019-10-16T01-01-00-00", "as written", hour_twice),
    ("hyphen", "Hyphen missing", "2021-0420", "the valid date", lambda s: re.match(r"^\d{4}-\d{4}$", s)),
    ("zone_no_time", "Zone with no time", "Sun, 29 Mar 2020GMT", "the date alone",
     lambda s: no_clock(s) and re.search(r"(GMT|UTC)$", s) and re.search(r"\d{4}", s)),
    ("doubled_sign", "Doubled sign", "2005-05-20T22:03:00--700", "one minus",
     lambda s: re.search(r"\d{2}:\d{2}(:\d{2})?--\d{3,4}$", s)),
    ("month_for_minutes", "Month for the minutes", "2024-10-30CET00:Oct", "the date alone",
     lambda s: re.match(r"^\d{4}-\d{2}-\d{2}[A-Z]{3,5}\d{2}:[^\d\s:]+$", s)),
    ("glued_offset", "Time glued to the offset", "2023-15-Декабрь GMT+00003:30", "offset, then time",
     lambda s: re.search(r"GMT[+-]\d{4}\d{1,2}:\d{2}$", s)),
    ("greek_ampm", "Greek AM/PM look-alike", "9:18 ΠΜ", "read in Greek",
     lambda s: re.search(r"(?<![^\W\d_])(ΠΜ|ΜΜ)(?![^\W\d_])", s)),
    ("mixed_sign", "Mixed signs", "17:04:43-+0200", "as written",
     lambda s: re.search(r"\d{2}:\d{2}(:\d{2})?(-\+|\+-)\d{2}:?\d{2}$", s)),
    ("czech_month", "Czech month outside CLDR", "čen 29 2005 14:00", "read in Czech",
     lambda s: re.search(r"(?i)(?<!\w)(čen|čec)(?!\w)", s)),
    ("letter_digit", "Letter O for a zero", "2022-03-2OT09:30", "the smallest repair",
     lambda s: re.search(r"(?<=\d)[OoIl](?=\d|T)|(?<=[-/:])[OoIl](?=\d)", s)),
    ("z_offset", "Z before an offset", "2024-10-24T10:00Z-5", "the written offset",
     lambda s: re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?s?Z[+-]\d{1,2}(?::?\d{2})?$", s)),
]
