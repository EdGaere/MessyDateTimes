"""
dtlex.py : value classification, shape, phenomenon flags and locale guess for one
date-property string. Shared by scan_extraction.py (classification only, hot path) and
features.py (everything else, run once per DISTINCT non-canonical string).

CLASSES
  absent        the TSV marker "None": the node did not carry the property (not a value)
  empty         present but blank / whitespace / a placeholder token (null, undefined, ...)
  canonical     ISO 8601 EXTENDED format, exact string, valid field ranges:
                  YYYY | YYYY-MM | YYYY-MM-DD [ T hh:mm [:ss [.f+]] [ Z | +hh:mm | +hhmm | +hh ] ]
                (reduced precision allowed; a basic-format offset +hhmm after an extended
                time is accepted because every parser and schema.org validator accepts it)
  noncanonical  everything else. ISO-like strings that miss the definition (space separator,
                padding, basic format, out-of-range fields, trailing junk) are kept and carry
                the ISO_VARIANT flag + a subtype, so they can be filtered downstream.

SHAPE tokens: each digit -> 9; a month name (any Babel language) -> M; a weekday name -> W;
am/pm after a digit -> P; a time-zone abbreviation (GMT, CET, ...) -> Z; 'T' between digits
-> T; an ordinal suffix after a digit (st nd rd th er) -> o; any other letter run -> A;
CJK date characters (年月日時分秒...) kept literally; punctuation kept; whitespace -> one space.
"""
import re
import unicodedata
from collections import Counter
from datetime import date

# --------------------------------------------------------------------------- classification

MISSING_TOKENS = {"null", "nan", "undefined", "n/a", "na", "-", "--", "none", "nil", "false",
                  "0", "tbd", "tba", "n.a.", "unknown"}

CANON = re.compile(
    r"(\d{4})(?:-(\d{2})(?:-(\d{2})"
    r"(?:T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:Z|[+-]\d{2}(?::?\d{2})?)?)?)?)?")

DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _valid(m) -> bool:
    mo, d, hh, mi, ss = m.group(2), m.group(3), m.group(4), m.group(5), m.group(6)
    if mo is not None:
        mo = int(mo)
        if not 1 <= mo <= 12:
            return False
        if d is not None:
            d = int(d)
            if not 1 <= d <= DAYS_IN_MONTH[mo - 1]:
                return False
    if hh is not None:
        if int(hh) > 24 or int(mi) > 59:
            return False
        if ss is not None and int(ss) > 60:
            return False
    return True


def classify(v: str) -> str:
    """absent / empty / canonical / noncanonical (the hot path: keep it cheap)"""
    if v == "None":
        return "absent"
    m = CANON.fullmatch(v)
    if m is not None and _valid(m):
        return "canonical"
    s = v.strip()
    if not s or s.lower() in MISSING_TOKENS:
        return "empty"
    return "noncanonical"


def canonical_precision(v: str) -> str:
    """year / month / date / datetime / datetime_tz for a canonical string"""
    n = len(v)
    if n == 4:
        return "year"
    if n == 7:
        return "month"
    if n == 10:
        return "date"
    if v.endswith("Z") or re.search(r"[+-]\d{2}(:?\d{2})?$", v[10:]):
        return "datetime_tz"
    return "datetime"


def canonical_date_part(v: str):
    """YYYY-MM-DD of a canonical full-date string, else None"""
    return v[:10] if len(v) >= 10 else None


# --------------------------------------------------------------------------- lexicon

def build_lexicon():
    """
    month / weekday tokens over every Babel base language:
      MONTH[token] = {lang: month 1..12}, DAY[token] = {lang: weekday 0..6 (Mon=0)}
    format + stand-alone, wide + abbreviated; dots stripped; casefolded; an accent-stripped
    copy of every token is added for the same language (web text drops diacritics).
    Multi-word names and names containing digits are skipped (CJK months are '1月', handled
    by the CJK literal characters instead).
    """
    from babel import Locale, localedata
    months, days = {}, {}
    # CLDR root's names are English abbreviations that locales without their own
    # stand-alone forms inherit; they say nothing about the language
    root = Locale.parse("root")

    def add(table, name, lang, idx):
        for tok in {name, strip_accents(name)}:
            tok = tok.casefold().strip(".").strip()
            if len(tok) < 2 or not tok[0].isalpha() or \
                    not all(c.isalpha() or unicodedata.category(c)[0] == "M" for c in tok):
                continue
            table.setdefault(tok, {}).setdefault(lang, set()).add(idx)

    for ident in localedata.locale_identifiers():
        if "_" in ident or ident not in LANGS:
            continue
        try:
            loc = Locale.parse(ident)
        except Exception:
            continue
        for ctx in ("format", "stand-alone"):
            for width in ("wide", "abbreviated"):
                try:
                    for i, n in loc.months[ctx][width].items():
                        if ident == "en" or n != root.months[ctx][width].get(i):
                            add(months, n, ident, int(i))
                    for i, n in loc.days[ctx][width].items():
                        if ident == "en" or n != root.days[ctx][width].get(i):
                            add(days, n, ident, int(i))
                except Exception:
                    continue
    # common English variants Babel does not list
    for tok, i in (("sept", 9), ("june", 6), ("july", 7)):
        months.setdefault(tok, {}).setdefault("en", set()).add(i)
    for tok, i in (("tues", 1), ("tue", 1), ("thur", 3), ("thurs", 3), ("weds", 2), ("thu", 3)):
        days.setdefault(tok, {}).setdefault("en", set()).add(i)
    # tokens that are far more often something else in date strings
    for tok in STOP_TOKENS:
        months.pop(tok, None)
        days.pop(tok, None)
    return months, days


LETTERS_ONLY = re.compile(r"[^\W\d_]+")

# the base languages the lexicon is built from: the main web languages. Babel's full list
# (~500 base languages) made common English words month names somewhere ("days", "fri").
LANGS = set("""en de fr es it pt nl pl ru uk be cs sk sl hr sr bs bg mk ro hu fi et lv lt sv da
nb nn is fo el tr az kk uz ky tk ka hy id ms jv su fil vi th lo km my ja zh ko ar fa he ur hi bn
ta te mr gu kn ml pa si ne sq ca eu gl ast cy ga gd br oc co rm lb fy mt af sw zu xh yo ig ha so
am la eo""".split())

# am/pm, tz, ordinals, ISO letters, frequent function words that some locale lists as an
# abbreviation (checked against the data: these collide with labels, not dates)
STOP_TOKENS = {"am", "pm", "at", "on", "de", "of", "le", "la", "el", "um", "st", "nd", "rd",
               "th", "er", "t", "z", "utc", "gmt", "est", "cet", "a", "e", "o", "i", "y", "u",
               "en", "em", "et", "da", "do", "di", "du", "in", "is", "it", "to", "by", "or",
               "se", "si", "so", "un", "us", "ma", "mi", "mo", "po", "pa", "pe", "pi", "ti",
               "ne", "ni", "no", "na", "ka", "ki", "ku", "ta", "te", "tu", "ve", "vi", "za",
               "ze", "zo", "al", "as", "an", "be", "he", "me", "we", "ja", "je", "il", "ha"}

TZ_ABBREV = {"cet", "cest", "eet", "eest", "wet", "west", "bst", "ist", "est", "edt", "cst",
             "cdt", "mst", "mdt", "pst", "pdt", "akst", "akdt", "hst", "aest", "aedt", "acst",
             "acdt", "awst", "nzst", "nzdt", "jst", "kst", "hkt", "sgt", "msk", "wib", "wita",
             "wit", "pht", "ict", "brt", "art", "clt", "mez", "mesz", "sast", "cat", "eat",
             "wat", "ast", "adt", "nst", "ndt", "pkt", "aet", "et", "pt", "ct", "mt"}
GMT_UTC = {"gmt", "utc", "ut"}
ORDINALS = {"st", "nd", "rd", "th", "er", "e", "eme", "ème", "º", "ª", "nd.", "o", "a"}
CJK_DATE = set("年月日时時分秒点點号號년월일시분초")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


# --------------------------------------------------------------------------- features

WS = re.compile(r"\s+")
TOKEN = re.compile(r"\d|[^\W\d_]+|\s+|.", re.S)


def split_tokens(s):
    """digits one by one; letter runs INCLUDING combining marks (Devanagari, Thai, Bengali
    vowel signs are category M, not \\w); whitespace runs; any other character alone"""
    out = []
    buf, kind = [], None
    for c in s:
        if c.isdigit():
            k = "d"
        elif c.isalpha() or (unicodedata.category(c)[0] == "M" and kind == "l"):
            k = "l"
        elif c.isspace():
            k = "s"
        else:
            k = "o"
        if k == kind and k in ("l", "s"):
            buf.append(c)
            continue
        if buf:
            out.append("".join(buf))
        buf, kind = [c], k
    if buf:
        out.append("".join(buf))
    return out
AMPM = re.compile(r"(?i)(?<=\d)(\s?)(a\.\s?m\.?|p\.\s?m\.?|am|pm)(?![^\W\d_])")
SENT_AMPM = ""

TIME_RE = re.compile(r"\d{1,2}\s?:\s?\d{2}|\d{1,2}h\d{2}|\d[時时点시]|T\d{2}|" + SENT_AMPM)
FRAC_RE = re.compile(r":\d{2}[.,]\d{1,9}(?!\d)")
OFFSET_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?\s?(?:Z\b|[+\-−]\d{1,2}(?::?\d{2})?\b)")
GMT_OFF_RE = re.compile(r"(?i)\b(?:gmt|utc)\s?[+\-−]\s?\d{1,2}(?::?\d{2})?")
NAMED_TZ_RE = re.compile(r"\((?=[^)]*[^\W\d_]{3})[^)]{3,}\)|(?<![A-Za-z])[A-Z][a-z]+/[A-Z][A-Za-z_]+")
# sentinel dates: zero / minimum years, the Unix epoch at midnight, 1900-01-01, 9999-12-31
PLACEHOLDER_DATE = re.compile(r"(?<!\d)(?:000[01][-/.]\d|\d{1,2}[-/.]\d{1,2}[-/.]000[01](?!\d)|1970-01-01[ T]00:00|"
                              r"1900-01-01|9999-12-31|31[-/.]12[-/.]9999|12/31/9999|01/01/1970 00:00|01\.01\.1970 00:00)")
HTML_TAG = re.compile(r"</?[a-zA-Z][a-zA-Z0-9]*(?:\s[^>]*)?/?>")
DOUBLED = re.compile(r"(.{6,}?)\s*\1", re.S)
NON_ASCII_DIGIT = re.compile(r"[^\x00-\x7f]")
HTML_ENT = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[a-zA-Z]{2,8});")
RELATIVE = re.compile(r"(?i)\b(?:ago|yesterday|today|tomorrow|hace|il y a|gestern|heute|vorgestern|"
                      r"geleden|temu|fa|hier|aujourd'hui|ieri|oggi|ontem|hoje|dün|bugün)\b|назад|前")
EPOCH = re.compile(r"\d{10}(?:\d{3})?")
YEAR4_ANY = re.compile(r"(?<!\d)\d{4}(?!\d)")


class _Year4:
    """4-digit years 1000-2999 in any script's digits (Persian, Devanagari, ...)"""
    @staticmethod
    def findall(s):
        return [y for y in YEAR4_ANY.findall(s) if 1000 <= int(y) <= 2999]


YEAR4 = _Year4()
TRIPLE = re.compile(r"(?<![\d:])(\d{1,4})([./\-])(\d{1,2})\2(\d{1,4})(?![\d:])")
PAIR = re.compile(r"(?<![\d:./\-])(\d{1,4})([./\-])(\d{1,4})(?![\d:./\-])")
URL_RE = re.compile(r"(?i)https?://|www\.")

# ISO variant tests (on the raw value)
ISO_SPACE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2}(\.\d+)?)?\s?(Z|[+-]\d{2}(:?\d{2})?)?")
ISO_BASIC = re.compile(r"\d{8}(T\d{4}(\d{2})?(\.\d+)?(Z|[+-]\d{2}(\d{2})?)?)?")
ISO_UNPAD = re.compile(r"\d{4}-\d{1,2}-\d{1,2}([T ]\d{1,2}:\d{1,2}(:\d{1,2}(\.\d+)?)?)?(Z|[+-]\d{1,2}(:?\d{2})?)?")
ISO_PREFIX = re.compile(r"\d{4}-\d{2}-\d{2}")


PLACEHOLDER = re.compile(r"0000-|\d{4}-00-|\d{4}-\d{2}-00")


def iso_variant(v: str):
    """subtype of an ISO-like non-canonical string, else None"""
    m = CANON.fullmatch(v)
    if m and _valid(m):
        return None
    s = v.strip()
    if PLACEHOLDER.match(s):
        return "ISO_INVALID_FIELD"
    if s != v:
        m = CANON.fullmatch(s)
        if m and _valid(m):
            return "ISO_PADDED"
    m = CANON.fullmatch(s)
    if m and not _valid(m):
        return "ISO_INVALID_FIELD"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[tT]\d{2}:\d{2}.*", s) and ("t" in s[10:11] or s.endswith("z")):
        return "ISO_LOWERCASE"
    if ISO_SPACE.fullmatch(s):
        m = CANON.fullmatch(s.replace(" ", "T", 1).replace(" ", ""))
        return "ISO_SPACE_SEP" if (m is None or _valid(m)) else "ISO_INVALID_FIELD"
    if ISO_BASIC.fullmatch(s):
        return "ISO_BASIC"
    if ISO_UNPAD.fullmatch(s) and re.search(r"(?<![\d.])\d(?!\d)", re.sub(r"(Z|[+-]\d{1,2}(:?\d{2})?)$", "", s)):
        return "ISO_UNPADDED"
    if ISO_PREFIX.match(s):
        return "ISO_PREFIX_JUNK"
    return None


class Featurizer:
    def __init__(self):
        self.months, self.days = build_lexicon()
        self.en_months = {t for t, d in self.months.items() if "en" in d}
        self.en_days = {t for t, d in self.days.items() if "en" in d}

    def tokens(self, s: str):
        """(kind, text) tokens of a whitespace-normalised string"""
        s = AMPM.sub(lambda m: m.group(1) + SENT_AMPM, s)
        out = []
        prev = ""
        for t in split_tokens(s):
            if t.isdigit():
                out.append(("9", t))
            elif t == SENT_AMPM:
                out.append(("P", t))
            elif t.isspace():
                out.append((" ", " "))
            elif t in CJK_DATE:
                out.append(("C", t))
            elif t[0].isalpha():
                if any(c in CJK_DATE for c in t):
                    # a letter run that carries CJK date characters: split it
                    for c in t:
                        out.append(("C", c) if c in CJK_DATE else ("A", c))
                    prev = t
                    continue
                f = t.casefold()
                if t in ("T", "Z") and prev[-1:].isdigit():
                    out.append((t, t))
                elif prev[-1:].isdigit() and f in ORDINALS:
                    out.append(("o", t))
                elif f in GMT_UTC or f in TZ_ABBREV and t.isupper():
                    out.append(("Z", t))
                elif f in self.en_months:
                    out.append(("M", f))
                elif f in self.en_days:
                    out.append(("W", f))
                elif f in self.months and f in self.days:
                    out.append(("X", f))       # resolved below
                elif f in self.months:
                    out.append(("M", f))
                elif f in self.days:
                    out.append(("W", f))
                else:
                    out.append(("A", t))
            else:
                out.append((t, t))
            prev = t
        if any(k == "X" for k, _ in out):
            has_m = any(k == "M" for k, _ in out)
            out = [(("W" if has_m else "M"), t) if k == "X" else (k, t) for k, t in out]
        return out

    def features(self, raw: str, page_lang: str = None):
        s = WS.sub(" ", raw).strip()
        toks = self.tokens(s)
        if TRIPLE.search(s):
            # a full numeric date is present: a name that can be a weekday is the weekday
            toks = [("W", t) if k == "M" and t in self.days else (k, t) for k, t in toks]
        shape = "".join(k for k, _ in toks)
        flags = []
        kinds = [k for k, _ in toks]

        if s != raw:
            flags.append("NORMALISED_WHITESPACE")
        if any(ord(c) > 127 for c in raw):
            flags.append("NON_ASCII")
        iv = iso_variant(raw)
        if iv:
            flags += ["ISO_VARIANT", iv]
        if not any(c.isdigit() for c in s):
            flags.append("NO_DIGITS")
        if EPOCH.fullmatch(s):
            flags.append("EPOCH")
        if URL_RE.search(s):
            flags.append("URL")
        if PLACEHOLDER_DATE.search(s) or PLACEHOLDER.match(s):
            flags.append("PLACEHOLDER")
        if HTML_TAG.search(raw):
            flags.append("HTML_TAG")
        if HTML_ENT.search(raw):
            flags.append("HTML_ENTITY")
        if RELATIVE.search(s):
            flags.append("RELATIVE")

        # label / trailing text: a free letter run before the first or after the last date token
        core = [i for i, k in enumerate(kinds) if k in ("9", "M", "W", "C")]
        if core:
            if "A" in kinds[:core[0]]:
                flags.append("LABEL_PREFIX")
            if "A" in kinds[core[-1] + 1:]:
                flags.append("TRAILING_TEXT")

        # names and languages
        month_toks = [t for k, t in toks if k == "M"]
        day_toks = [t for k, t in toks if k == "W"]
        cover = Counter()
        for t in month_toks:
            cover.update(self.months[t].keys())
        for t in day_toks:
            cover.update(self.days[t].keys())
        name_langs = None
        if cover:
            top = max(cover.values())
            name_langs = {lang for lang, n in cover.items() if n == top}
        if month_toks:
            flags.append("MONTH_NAME")
        if day_toks:
            flags.append("WEEKDAY_NAME")
        non_en = [t for t in month_toks if t not in self.en_months] + \
                 [t for t in day_toks if t not in self.en_days]
        if non_en:
            flags.append("NON_ENGLISH_NAME")
        locale_guess = guess_locale(name_langs, bool(non_en), page_lang, month_toks or day_toks)
        if "C" in kinds:
            flags.append("CJK_DATE_CHARS")
            if not month_toks:
                locale_guess = "ko" if re.search("[\uac00-\ud7af]", s) else "zh|ja"

        # time / zone
        has_time = bool(TIME_RE.search(AMPM.sub(lambda m: m.group(1) + SENT_AMPM, s)))
        if not has_time:
            flags.append("TIME_ABSENT")
        if FRAC_RE.search(s):
            flags.append("MICROSECONDS")
        tz = []
        if OFFSET_RE.search(s) or GMT_OFF_RE.search(s):
            tz.append("TZ_OFFSET")
        if any(k == "Z" and t.casefold() in GMT_UTC for k, t in toks):
            tz.append("TZ_GMT_UTC")
        if any(k == "Z" and t.casefold() in TZ_ABBREV for k, t in toks):
            tz.append("TZ_ABBREV")
        if NAMED_TZ_RE.search(s) and (tz or has_time):
            tz.append("TZ_NAMED")
        if tz:
            flags += ["TZ_PRESENT"] + tz

        # numeric structure
        years4 = YEAR4.findall(s)
        triples = TRIPLE.findall(s)
        num = None
        if triples:
            a, sep, b, c = triples[0]
            num = numeric_reading(a, sep, b, c)
        if not month_toks and triples:
            flags.append("ALL_NUMERIC")
        if num:
            flags += num["flags"]
        doubled = DOUBLED.fullmatch(s) is not None and any(c.isdigit() for c in s)
        if doubled:
            flags.append("DOUBLED")
        if len(set(years4)) > 1 or len(triples) > 1 or len(month_toks) > 1 or doubled:
            flags.append("MULTI_DATE")
        if any(c.isdigit() and ord(c) > 127 for c in s):
            flags.append("NON_ASCII_DIGITS")
        ys = [int(y) for y in YEAR4_ANY.findall(s)]
        if any(2400 <= y <= 2700 for y in ys) and re.search("[\u0e00-\u0e7f]", s) \
                or any(1300 <= y <= 1499 for y in ys) and re.search("[\u0600-\u06ff]", s):
            flags.append("NON_GREGORIAN_YEAR")

        # day / year presence for name-based dates
        small = small_numbers(s)
        if month_toks and not triples:
            if not years4:
                if len(small) >= 2 or re.search(r"'\d{2}\b", s):
                    flags.append("TWO_DIGIT_YEAR")
                else:
                    flags.append("YEAR_ABSENT")
            elif not small:
                flags.append("NO_DAY")
        if not month_toks and not triples:
            pair = PAIR.search(s)
            if pair and (len(pair.group(1)) == 4 or len(pair.group(3)) == 4) and not iv:
                flags.append("NO_DAY")
            elif years4 and not small and not has_time and len(years4) == 1:
                flags += ["NO_DAY", "YEAR_ONLY"]
        if has_time and not years4 and not triples and not month_toks and not day_toks \
                and "C" not in kinds:
            flags.append("TIME_ONLY")

        # weekday disambiguation of an ambiguous numeric date
        wd = None
        if num and num.get("ambiguous") and day_toks:
            wd = weekday_resolution(num, day_toks, self.days)
            if wd:
                flags.append("WEEKDAY_RESOLVES_" + wd)

        return {
            "shape": shape,
            "flags": sorted(set(flags)),
            "locale_guess": locale_guess,
            "name_langs": "|".join(sorted(name_langs)[:12]) if name_langs else "",
            "n_name_langs": len(name_langs) if name_langs else 0,
            "num": num,
        }


def small_numbers(s):
    """1-2 digit numbers that are not part of a time, a longer number or a fraction"""
    t = re.sub(r"\d{1,2}\s?:\s?\d{2}(\s?:\s?\d{2})?([.,]\d+)?", " ", s)
    t = re.sub(r"[+\-−]\d{2}:?\d{2}", " ", t)
    return re.findall(r"(?<![\d.,])\d{1,2}(?![\d])", t)


def numeric_reading(a, sep, b, c):
    """the two readings of a numeric date triple; flags ALL_NUMERIC structure"""
    flags = []
    ia, ib, ic = int(a), int(b), int(c)
    out = {"sep": sep, "a": ia, "b": ib, "c": ic, "ambiguous": False}
    if len(a) == 4:
        out["order"] = "Y_FIRST"
        flags.append("Y_FIRST")
        out["year"] = ia
        return dict(out, flags=flags)
    if len(c) == 4:
        out["year"] = ic
    elif len(c) <= 2 and len(a) <= 2:
        flags.append("TWO_DIGIT_YEAR")
        out["year"] = 2000 + ic if ic < 50 else 1900 + ic
    else:
        out["order"] = "OTHER"
        return dict(out, flags=flags)
    out["order"] = "Y_LAST"
    if 1 <= ia <= 12 and 1 <= ib <= 12:
        if ia == ib:
            flags.append("DM_EQUAL")
        else:
            flags.append("DM_AMBIGUOUS")
            out["ambiguous"] = True
    elif ia > 12 and 1 <= ib <= 12:
        flags.append("DMY_FORCED")
    elif ib > 12 and 1 <= ia <= 12:
        flags.append("MDY_FORCED")
    else:
        flags.append("NUMERIC_INVALID")
    return dict(out, flags=flags)


def weekday_resolution(num, day_toks, days):
    """'DMY' or 'MDY' when the weekday name fits exactly one reading, else None"""
    idx = set()
    for t in day_toks:
        for s in days[t].values():
            idx |= s
    y, a, b = num["year"], num["a"], num["b"]
    fits = []
    for name, (mo, d) in (("DMY", (b, a)), ("MDY", (a, b))):
        try:
            if date(y, mo, d).weekday() in idx:
                fits.append(name)
        except ValueError:
            pass
    return fits[0] if len(fits) == 1 else None


def guess_locale(name_langs, non_en, page_lang, has_names):
    """
    name-based language when the month/weekday names fix it; page lang breaks ties;
    'en' wins a tie when every name is an English token; numeric strings fall back to
    'page:<lang>' or 'unknown'
    """
    pl = (page_lang or "").split("-")[0].lower() or None
    if pl in ("none", ""):
        pl = None
    if not has_names or not name_langs:
        return f"page:{pl}" if pl else "unknown"
    if len(name_langs) == 1:
        return next(iter(name_langs))
    if pl and pl in name_langs:
        return pl
    if not non_en and "en" in name_langs:
        return "en"
    return "ambiguous"
