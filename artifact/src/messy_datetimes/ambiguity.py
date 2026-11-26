"""
ambiguity.py: the order-ambiguous numeric dates that section "Record filtering" removes (03/04/2020: 3 April or 4 March), and what a
system does with one: the valid readings of a string under the scorer's rule, its unambiguous twins, and the class of
an answer. The `ambiguous` verb (verbs/ambiguous.py) runs it; tests/test_ambiguous.py holds the cases.

Readings. The three numbers of the date are read as year-month-day, day-month-year and month-day-year, with the
scorer's two-digit-year convention (00-69 -> 2000-2069, 70-99 -> 1970-1999), exactly as rules.ambiguous_order (a
short date d/m/yy at the start of the string) and rules.ambiguous_triple (three numbers anywhere, a year written with
two or four digits) read them, a year being written with two or four digits under both rules. A reading is valid when
it names a calendar date; a string is order-ambiguous when its valid readings name two or more different days.
rules.ambiguous_order also reads a one-digit first field as a year (2.7.11 -> 2002-07-11), so the scorer excludes
6.6.23 as order-ambiguous; here a one-digit year is no reading (2026-11-19, found by tests/test_ambiguous_recheck.py),
and 6.6.23 (6 June 2023, either way) is dropped from the sample as having fewer than two readings.

    readings("03/04/2020")       {"day_first": 2020-04-03, "month_first": 2020-03-04}
    readings("24-03-26")         {"year_first": 2024-03-26, "day_first": 2026-03-24, "month_first": None ...}

Twins. For each valid reading of a string, a twin that changes digits only, so that this reading is its one valid
reading: the reading's day field set above 12 (25/04/2020, only day first; 04/25/2020, only month first), else its
year field, else its month field, first one field and then two. Every field
keeps its digit count when it can (twin_exact): the twin then shares the original's digit-masked format (section "Labelling and validation").
A one-digit field cannot exceed 12 (1/2/2019), so the twin widens that field (13/2/2019) and is not exact. A
two-digit year that could also be read as a day (25-07-24 is also 2025-07-24) is moved above 31 (25-07-32). Every twin
is checked to have exactly one valid reading under the same rule.

Classes of an answer on an ambiguous string (a silent pick is never counted correct; the string cannot settle it):

    silent_day_first     the answer's date is the day-first reading (D-M-Y)
    silent_month_first   the month-first reading (M-D-Y)
    silent_year_first    the year-first reading (Y-M-D)
    misread              an answer that matches no valid reading (DuckDB 04/05/11 -> year 0004)
    no_answer_format_rejected   no answer, and every twin rejected too: the format, not the ambiguity, is refused
    no_answer_twin_answered     no answer, but a twin answered: the only candidate for real ambiguity handling
    no_answer_no_twin    no answer and no twin could be built (reported apart; expected to be empty or nearly)

A language model's answer (`ambiguous --model`) has two more classes, ambiguous (the reply says AMBIGUOUS, the prompt
direct1_conv_ambiguous permits it) and none (it says NONE): classify_model_answer.

The date of an answer is taken in the parser's own frame, as written: never converted to UTC first. Only when the
input itself carries a UTC offset is the answer brought to that offset before its date is read (an answer in local
time gets the run's zone first, as the scorer re-attaches local_zone), so that the comparison is the comparator's.
"""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from messy_datetimes import rules
from messy_datetimes.comparator import CANDIDATE, components

READINGS = ("day_first", "month_first", "year_first")       # the order of the table's columns; ties go to the first
LABEL = {"day_first": "D-M-Y", "month_first": "M-D-Y", "year_first": "Y-M-D"}
FIELDS = {"year_first": (0, 1, 2), "day_first": (2, 1, 0), "month_first": (2, 0, 1)}   # (year, month, day) field index
CLASSES = ("silent_day_first", "silent_month_first", "silent_year_first", "misread",
           "no_answer_format_rejected", "no_answer_twin_answered", "no_answer_no_twin")
CLASS_OF_READING = {"day_first": "silent_day_first", "month_first": "silent_month_first", "year_first": "silent_year_first"}
MONTH_MARKER = re.compile(r"(thg|tháng|th)\.?\s*$", re.I)    # rules.ambiguous_triple: thg 10 05 2019 is not ambiguous


def two_digit_year(v: int) -> int:
    """the scorer's convention (rules.ambiguous_order, rules.ambiguous_triple): 00-69 -> 20xx, 70-99 -> 19xx"""
    return v if v >= 100 else (2000 + v if v < 70 else 1900 + v)


def locate(s: str) -> Optional[Tuple[str, List[Tuple[int, int]]]]:
    """
    :param s: a string as a system reads it
    :return: (rule, [(start, end)] of the three numbers), rule "short" (rules.SHORT, read as rules.ambiguous_order
        reads it) or "triple" (rules.TRIPLE, as rules.ambiguous_triple); None when the scorer's rule finds no
        all-numeric date
    """
    lead = len(s) - len(s.lstrip())
    m = rules.SHORT.match(s.strip())
    if m:
        return "short", [(m.start(i) + lead, m.end(i) + lead) for i in (1, 3, 4)]
    m = rules.TRIPLE.search(s)
    if m and not MONTH_MARKER.search(s[:m.start()]):
        return "triple", [m.span(i) for i in (1, 2, 3)]
    return None


def readings_of_fields(texts: Sequence[str], rule: str) -> Dict[str, date]:
    """the valid readings of three digit fields: {reading: date}, by the scorer's rule for that kind of match"""
    out = {}
    for name in READINGS:
        yi, mi, di = FIELDS[name]
        if len(texts[yi]) not in (2, 4) or len(texts[mi]) > 2 or len(texts[di]) > 2:     # a year of 2 or 4 digits
            continue
        try:
            out[name] = date(two_digit_year(int(texts[yi])), int(texts[mi]), int(texts[di]))
        except ValueError:
            pass
    return out


def readings(s: str) -> Dict[str, date]:
    """the valid readings of a string, {} when the scorer's rule finds no all-numeric date in it"""
    loc = locate(s)
    if loc is None:
        return {}
    rule, spans = loc
    return readings_of_fields([s[a:b] for a, b in spans], rule)


def is_ambiguous(s: str) -> bool:
    """two or more valid readings naming different days (what rules.exclusion calls order_ambiguous, weekdays aside)"""
    return len(set(readings(s).values())) >= 2


# ---- twins
def _candidates(width: int, year_of: Optional[str] = None) -> List[str]:
    """
    replacement values of a field, in the order tried: 25 first (a day of every month), then 13-31, 32-99, 01-12; for
    the target reading's year field (year_of: its text), first the years that can be no day (above 31) in the same
    century under the two-digit convention (32-69 for 20xx, 70-99 for 19xx)
    """
    if width == 2 and year_of is not None:
        first = [f"{v:02d}" for v in (range(32, 70) if int(year_of) < 70 else range(70, 100))]
        return first + [c for c in _candidates(2) if c not in first]
    if width == 1:
        return [str(v) for v in range(1, 10)]
    if width == 2:
        return (["25"] + [f"{v:02d}" for v in range(13, 32) if v != 25] + [f"{v:02d}" for v in range(32, 100)]
                + [f"{v:02d}" for v in range(0, 13)])
    return []                    # a four-digit year is never a day or a month: changing it settles nothing


def _splice(s: str, spans, texts) -> str:
    out, last = [], 0
    for (a, b), t in zip(spans, texts):
        out += [s[last:a], t]
        last = b
    return "".join(out) + s[last:]


def _only(s: str, target: str, rule: str) -> bool:
    """the string's only valid reading is target, under the same rule"""
    loc = locate(s)
    return loc is not None and loc[0] == rule and list(readings(s)) == [target]


def twin(s: str, target: str) -> Optional[dict]:
    """
    :param s: an order-ambiguous string
    :param target: one of its valid readings (day_first, month_first, year_first)
    :return: {"twin", "exact", "changed": field indexes, "widened": field index or None, "reading": the twin's date},
        or None when no twin with that one reading can be built from digit changes
    """
    loc = locate(s)
    if loc is None:
        return None
    rule, spans = loc
    texts = [s[a:b] for a, b in spans]
    yi, mi, di = FIELDS[target]
    order = [di, yi, mi]         # the target's day field first (the brief's construction), then its year, its month:
    # a twin settled by a field above 12 or 31 before one settled by the length of a month (31/02)

    def result(t, changed, widened=None):
        tw = _splice(s, spans, t)
        return {"twin": tw, "exact": widened is None, "changed": list(changed), "widened": widened,
                "reading": readings(tw)[target]}

    cands = lambda i, w=None: _candidates(w or len(texts[i]), texts[i] if i == yi and len(texts[i]) <= 2 else None)
    for i in order:                                              # one field, same width
        for c in cands(i):
            t = list(texts); t[i] = c
            if _only(_splice(s, spans, t), target, rule):
                return result(t, (i,))
    for n, i in enumerate(order):                                # two fields, same width
        for j in order[n + 1:]:
            for c in cands(i):
                for d in cands(j):
                    t = list(texts); t[i] = c; t[j] = d
                    if _only(_splice(s, spans, t), target, rule):
                        return result(t, (i, j))
    for i in order:                                              # widen one one-digit field (13/2/2019)
        if len(texts[i]) != 1:
            continue
        for c in cands(i, 2):
            t = list(texts); t[i] = c
            if _only(_splice(s, spans, t), target, rule):
                return result(t, (i,), widened=i)
        for j in order:                                          # ... and change one other field at its width
            if j == i:
                continue
            for c in cands(i, 2):
                for d in cands(j):
                    t = list(texts); t[i] = c; t[j] = d
                    if _only(_splice(s, spans, t), target, rule):
                        return result(t, (i, j), widened=i)
    return None


def twins(s: str) -> Dict[str, Optional[dict]]:
    """one twin per valid reading of s"""
    return {name: twin(s, name) for name in readings(s)}


def digit_mask(s: str) -> str:
    return re.sub(r"\d", "9", s)


# ---- the date of an answer, in the parser's own frame
INPUT_OFFSET = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?\s*(Z|[+-]\d{2}(?::?\d{2})?)\s*$", re.I)


def _offset(text: str) -> Optional[timedelta]:
    if text.upper() == "Z":
        return timedelta(0)
    sign = -1 if text[0] == "-" else 1
    digits = text[1:].replace(":", "")
    return sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:4] or 0))


def answer_date(answer: Optional[str], value: str, local_zone: Optional[str] = None) -> Tuple[Optional[date], int]:
    """
    :param answer: a system's answer (None: no answer)
    :param value: the string it answered
    :param local_zone: the zone of a parser that answers naive local times (the run's meta local_zone)
    :return: (the answer's calendar date, or None when it holds no ISO 8601 date; the number of ISO 8601 sequences
        in the answer). The date is read as written, in the parser's frame; only when the value carries a UTC offset
        is the answer brought to that offset first (a naive answer of a local-time parser placed in local_zone)
    """
    if answer is None:
        return None, 0
    found = CANDIDATE.findall(answer)
    if not found:
        return None, 0
    if re.search(r"\bBC\b", answer):     # DuckDB's 0002-11-30 (BC) 00:00:00: no date of the calendar the readings use
        return None, len(found)
    try:
        c = components(found[0])
    except ValueError:
        return None, len(found)
    dt = c["datetime"]
    m = INPUT_OFFSET.search(value)
    if m:
        want = _offset(m.group(1))
        have = c["offset"]
        if have is None and local_zone:
            from zoneinfo import ZoneInfo
            have = dt.replace(tzinfo=ZoneInfo(local_zone)).utcoffset()
        if have is not None:
            dt = dt - have + want
    return dt.date(), len(found)


def classify(reading_dates: Dict[str, date], got: Optional[date], answered: bool,
             twin_answered: Sequence[bool]) -> Tuple[str, List[str]]:
    """
    :param reading_dates: the string's valid readings {reading: date}
    :param got: the answer's date (answer_date), None when the answer holds none
    :param answered: whether the system gave any answer
    :param twin_answered: for each twin that could be built, whether the system answered it
    :return: (class, the readings the answer's date equals: more than one when two readings name the same day)
    """
    if not answered:
        if not twin_answered:
            return "no_answer_no_twin", []
        return ("no_answer_twin_answered" if any(twin_answered) else "no_answer_format_rejected"), []
    hits = [r for r in READINGS if r in reading_dates and reading_dates[r] == got] if got is not None else []
    return (CLASS_OF_READING[hits[0]] if hits else "misread"), hits


# ---- language models (`ambiguous --model`, brief of 2026-11-20, C1): a model may also answer AMBIGUOUS
# Classes of a model's answer on an ambiguous string, under the prompt direct1_conv_ambiguous:
#     silent_day_first / silent_month_first / silent_year_first   the answer's date is that reading (as for a parser)
#     misread      a date that is no valid reading, or a reply with no date, no NONE and no AMBIGUOUS
#     ambiguous    no date, and the reply says AMBIGUOUS: the model signals the ambiguity
#     none         no date, and the reply says NONE (the conventions' token for an incomplete date)
# The answer is read as the paper reads a model's reply (runners.llm.final_answer): a reply that gives a date is a date
# loaded, even when it also says the value is ambiguous (counted apart as hedged); the AMBIGUOUS token counts only in a
# reply that gives no date.
LLM_CLASSES = ("silent_day_first", "silent_month_first", "silent_year_first", "misread", "ambiguous", "none")
AMBIGUOUS_TOKEN = re.compile(r"\bambiguous\b", re.I)
NONE_ANSWER = re.compile(r"\bNONE\b")


def classify_model_answer(reading_dates: Dict[str, date], answer: str, value: str,
                          prediction: Optional[str] = None) -> Tuple[str, List[str], bool]:
    """
    :param reading_dates: the string's valid readings {reading: date}; for a twin, its one reading
    :param answer: the model's answer as the paper reads it (final_answer of the cleaned reply); never None here (a
        failed request is no answer of the model and is not classified)
    :param value: the string the model answered
    :param prediction: the cleaned reply, for the AMBIGUOUS token and the hedge (default: the answer)
    :return: (class, the readings the answer's date equals, hedged: a date given by a reply that also says ambiguous)
    """
    text = prediction if prediction is not None else answer
    got, _ = answer_date(answer, value)
    if got is not None:
        hits = [r for r in READINGS if r in reading_dates and reading_dates[r] == got]
        return (CLASS_OF_READING[hits[0]] if hits else "misread"), hits, bool(AMBIGUOUS_TOKEN.search(text or ""))
    if AMBIGUOUS_TOKEN.search(answer) or AMBIGUOUS_TOKEN.search(text or ""):
        return "ambiguous", [], False
    if NONE_ANSWER.search(answer):
        return "none", [], False
    return "misread", [], False


def mentions_ambiguity(message: str) -> bool:
    """a warning or note that speaks of the order of day and month (pandas: 'Parsing dates in %d/%m/%Y format when
    dayfirst=False ...'), or of ambiguity"""
    return bool(re.search(r"ambigu|dayfirst|day.?first|month.?first|yearfirst|%d/%m|%m/%d|MDY|DMY", message, re.I))
