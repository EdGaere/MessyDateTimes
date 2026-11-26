"""
purity.py: the filters of section "Record filtering" that judge a whole digit-masked form, and the families (sections "Record filtering" and "Grouping into formats and families").
The paper's purity/ scripts, unchanged in what they compute:

    rate(example)        rules_purity.py: the deterministic rater, dtlex's flags mapped onto the questionnaire, plus the
                         digit-dependent exclusions the reader does not judge (placeholder, epoch)
    QUESTIONNAIRE        label_purity.py: the reader (Gemma 4 31B in the paper) answers it on the form's most frequent
                         string (temperature 0, free JSON validated key by key)
    field_skeleton(s)    skeleton_v2.py: CLDR-style skeleton from the full CLDR vocabulary (Babel, every locale)
    families(...)        families.py: the pure pool and its families, bottom up from the forms
    clean_iso(...)       clean_iso_forms.py: the near-canonical class A forms, the scored-apart control

A form leaves the pool when the reader finds context, a URL or code, several dates, a relative expression or a
non-Gregorian calendar; when the rules call it a placeholder or an epoch; when it holds neither a date nor a time; or
when it is canonical or near-canonical ISO 8601 of class A (clean_iso: a control) or strict ISO; or when it is
canonical ISO 8601 once trimmed, whatever its digits: the year alone (pool.canonical_form).
"""
import json
import re
import unicodedata
from collections import Counter
from os import path
from pathlib import Path

from messy_datetimes.rebuild.dtlex import GMT_UTC, TZ_ABBREV, Featurizer, classify
from messy_datetimes.rebuild.pool import canonical_form

# ---------------------------------------------------------------------------------------------------- rules_purity.py
_F = None


def rate(example: str) -> dict:
    """
    :param example: a trimmed string (a form's most frequent string)
    :return: the questionnaire's fields from the dtlex rules, plus placeholder and epoch (rules only)
    """
    global _F
    _F = _F or Featurizer()
    flags = set(_F.features(example)["flags"])
    return {"canonical": classify(example) == "canonical", "near_canonical": "ISO_VARIANT" in flags,
            "context": bool(flags & {"LABEL_PREFIX", "TRAILING_TEXT"}), "url_or_code": bool(flags & {"URL", "HTML_TAG", "HTML_ENTITY"}),
            "multiple": bool(flags & {"MULTI_DATE", "DOUBLED"}), "relative": "RELATIVE" in flags,
            "non_gregorian": "NON_GREGORIAN_YEAR" in flags,
            "date": "none" if "TIME_ONLY" in flags else ("partial" if flags & {"NO_DAY", "YEAR_ABSENT"} else "complete"),
            "has_time": "TIME_ONLY" in flags or "TIME_ABSENT" not in flags,
            "placeholder": "PLACEHOLDER" in flags, "epoch": "EPOCH" in flags}


# ---------------------------------------------------------------------------------------------------- label_purity.py
QUESTIONNAIRE = """You classify a string taken from a web page's date field (schema.org datePublished and similar). \
Answer only with the JSON object. Definitions:
- canonical: the whole string is exactly ISO 8601, e.g. 2024-03-05, 2024-03-05T14:30:00, 2024-03-05T14:30:00+02:00, \
2024-03-05T14:30:00Z.
- near_canonical: the string is year-month-day digits like ISO 8601 but differs only in formatting: a space instead of \
T (2024-03-05 14:30:00), missing or extra zero padding (2024-3-5), basic format (20240305T143000), lowercase t or z, \
an offset without colon (+0200), a trailing " UTC" or " +0000 UTC". Not near_canonical if the order is not \
year-month-day or if words are present.
- context: the string contains text that is not part of the datetime itself: labels ("Updated:", "Posted on", \
"Publié le"), author names, prose, units like "ago". Month names, weekday names, AM/PM words, time-zone names or \
abbreviations, and small connector words that belong to a date format in that language ("de" in "4 de abril de 2023", \
"at", "um") are NOT context.
- url_or_code: the datetime sits inside a URL, a file path, HTML/XML markup or program code.
- multiple: there is more than one date, or more than one time of day.
- relative: a relative expression such as "3 days ago", "yesterday", "in 2 hours".
- non_gregorian: the year belongs to a non-Gregorian calendar (Solar Hijri 1403, Buddhist 2567, Japanese era, ...).
- date: "complete" if day, month and year are all present, "partial" if some but not all, "none" if no date part.
- has_time: true if a time of day is present.
- language: ISO 639-1 code of the month or weekday words, "none" if the string has no such words.
Reply with exactly one JSON object and nothing else, with these keys: canonical, near_canonical, context, url_or_code, multiple, relative, non_gregorian (true/false each), date ("complete", "partial" or "none"), has_time (true/false), language (string)."""

SCHEMA = {
    "type": "object",
    "properties": {
        "canonical": {"type": "boolean"}, "near_canonical": {"type": "boolean"}, "context": {"type": "boolean"},
        "url_or_code": {"type": "boolean"}, "multiple": {"type": "boolean"}, "relative": {"type": "boolean"},
        "non_gregorian": {"type": "boolean"}, "date": {"type": "string", "enum": ["complete", "partial", "none"]},
        "has_time": {"type": "boolean"}, "language": {"type": "string"},
    },
    "required": ["canonical", "near_canonical", "context", "url_or_code", "multiple", "relative", "non_gregorian",
                 "date", "has_time", "language"],
    "additionalProperties": False,
}


def questionnaire_request(example: str) -> dict:
    """the chat request the reader answers for one form (system prompt, the string JSON-escaped)"""
    return {"temperature": 0, "max_tokens": 200,
            "messages": [{"role": "system", "content": QUESTIONNAIRE},
                         {"role": "user", "content": "String (JSON-escaped): " + json.dumps(example, ensure_ascii=False)}]}


def parse_questionnaire(text: str) -> dict:
    """the reader's reply as labels; raises ValueError unless it is exactly the schema's JSON"""
    text = text.strip()
    if text.startswith("```"):   # a fenced reply: take what is inside the fence
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    labels = json.loads(text)
    validate(labels)
    return labels


def validate(labels: dict) -> None:
    """raises ValueError unless the reply has exactly the schema's keys with the schema's types and enum values"""
    if not isinstance(labels, dict) or set(labels) != set(SCHEMA["required"]):
        raise ValueError(f"reply keys {sorted(labels) if isinstance(labels, dict) else type(labels).__name__}")
    for k, spec in SCHEMA["properties"].items():
        v = labels[k]
        if spec["type"] == "boolean" and not isinstance(v, bool):
            raise ValueError(f"{k} is not a boolean: {v!r}")
        if spec["type"] == "string" and (not isinstance(v, str) or ("enum" in spec and v not in spec["enum"])):
            raise ValueError(f"{k} is not a valid string: {v!r}")


# ---------------------------------------------------------------------------------------------------- skeleton_v2.py
_WARM = False


def warm_babel() -> None:
    """load Babel's locale data in the order of the paper's machine, once per process, before any other use of it"""
    global _WARM
    if _WARM:
        return
    from babel import Locale
    from babel.localedata import locale_identifiers
    known = set(locale_identifiers())
    order = [i for i in (Path(__file__).parent / "data" / "babel_load_order.txt").read_text().split() if i in known]
    for ident in order + sorted(known - set(order)):
        try:
            loc = Locale.parse(ident)
            for ctx in ("format", "stand-alone"):
                for w in ("wide", "abbreviated", "short", "narrow"):
                    loc.months.get(ctx, {}).get(w, {}); loc.days.get(ctx, {}).get(w, {})
                    loc.day_periods.get(ctx, {}).get(w, {})
        except Exception:
            continue
    _WARM = True


def lexicon() -> dict:
    """
    :return: {casefolded phrase: token}, token in MMMM MMM EEEE EEE a (month/weekday clash marked "M|E")
    """
    from babel import Locale
    from babel.localedata import locale_identifiers
    lex = {}

    def add(name, tok):
        # no digits (some locales abbreviate months as numbers: "12"); Latin names of one or two letters collide with
        # ordinary words ("de", "do", "ma") and are dropped except AM/PM words; a one-character non-Latin AM/PM word
        # (Arabic ص) is kept
        name = unicodedata.normalize("NFC", name) if name else name
        core = name.strip(".") if name else ""
        if not core or any(c.isdigit() for c in core):
            return
        # a single character is a name only as an AM/PM word (Arabic ص); single CJK characters such as 月 日 are also
        # weekday abbreviations and the date characters of 2024年1月10日
        if len(core) < 2 and tok != "a":
            return
        if core.isascii() and (len(core) < 2 or (len(core) <= 2 and tok != "a")):
            return
        k = unicodedata.normalize("NFC", name.casefold())   # casefold can decompose (Greek ΐ): recompose
        prev = lex.get(k)
        if prev is None or prev == tok:
            lex[k] = tok
        elif {prev[0], tok[0]} == {"M", "E"} or "|" in prev:
            lex[k] = "M|E"
        elif prev.startswith("MMM") and tok == "MMMM":   # wide wins over abbreviated for the same spelling
            lex[k] = "MMMM"

    # Babel's locale data depends on the order the locales are first loaded in (a locale's inherited names are merged
    # into a shallow copy of its parent's cached data), and Babel lists them in the file system's order. So the data
    # is loaded first in the order of the paper's machine (data/babel_load_order.txt, Babel 2.18.0), then read in name
    # order: the paper's field skeletons on 60,000 of 60,000 forms, on any machine
    warm_babel()
    for ident in sorted(locale_identifiers()):
        try:
            loc = Locale.parse(ident)
            for ctx in ("format", "stand-alone"):
                for width, tok in (("wide", "MMMM"), ("abbreviated", "MMM")):
                    for n in loc.months.get(ctx, {}).get(width, {}).values():
                        add(n, tok)
                for width, tok in (("wide", "EEEE"), ("abbreviated", "EEE"), ("short", "EEE")):
                    for n in loc.days.get(ctx, {}).get(width, {}).values():
                        add(n, tok)
                for width in ("wide", "abbreviated", "narrow"):
                    periods = loc.day_periods.get(ctx, {}).get(width, {})
                    for key in ("am", "pm"):
                        if key in periods:
                            add(periods[key], "a")
        except Exception:
            continue
    return lex


_SK = None


def _skeleton_regexes():
    global _SK
    if _SK is None:
        lex = lexicon()
        # longest first, so "a. m." wins over "a", "segunda-feira" over "segunda"; boundaries are checked against
        # letters only, so a name may touch a digit (午後3:04, 5Mar2024)
        phrase = re.compile(r"(?<![^\W\d_])(" + "|".join(re.escape(k) for k in sorted(lex, key=len, reverse=True)) +
                            r")(?![^\W\d_])", re.IGNORECASE)
        zone = re.compile(r"(?<![A-Za-z])(" + "|".join(sorted({z.upper() for z in GMT_UTC | TZ_ABBREV}, key=len, reverse=True))
                          + r")(?![A-Za-z])")
        ordinal = re.compile(r"(?<=9)(st|nd|rd|th|er|e|º|ª)(?![A-Za-z])", re.IGNORECASE)
        _SK = lex, phrase, zone, ordinal
    return _SK


def _token(lex, text: str):
    """the lexicon token of a matched phrase, or None when no case form of it is a key (Turkish İ casefolds to i +
    combining dot)"""
    for k in (text.casefold(), text.lower(), text):
        k = unicodedata.normalize("NFC", k)
        if k in lex:
            return lex[k]
    return None


def field_skeleton(s: str) -> str:
    """
    :param s: a trimmed string
    :return: its CLDR-style skeleton: month names MMMM/MMM, weekday names EEEE/EEE, AM/PM words a, zone abbreviations
        z, any decimal digit 9, an ordinal suffix after a digit o, everything else as written
    """
    lex, phrase, zone, ordinal = _skeleton_regexes()
    s = unicodedata.normalize("NFC", s)

    # a match must not touch a letter or a combining mark (Devanagari vowel signs are marks, not word characters)
    def free(m):
        before = s[m.start() - 1] if m.start() > 0 else ""
        after = s[m.end()] if m.end() < len(s) else ""
        return not any(c and unicodedata.category(c)[0] in "LM" for c in (before, after))
    matches = [m for m in phrase.finditer(s) if _token(lex, m.group(0)) is not None and free(m)]
    has_month = any(_token(lex, m.group(0)).startswith("M") and _token(lex, m.group(0)) != "M|E" for m in matches)
    out, last = [], 0
    for m in matches:
        tok = _token(lex, m.group(0))
        if tok == "M|E":
            tok = "EEE" if has_month else ("MMMM" if len(m.group(0).strip(".")) > 3 else "MMM")
        out.append(s[last:m.start()]); out.append("\x00" + tok + "\x01"); last = m.end()
    out.append(s[last:])
    text = "".join(out)
    # zones and digits only outside the name placeholders
    parts = re.split(r"(\x00[^\x01]*\x01)", text)
    for i, p in enumerate(parts):
        if p.startswith("\x00"):
            parts[i] = p[1:-1]
            continue
        p = zone.sub("z", p)
        p = "".join("9" if unicodedata.category(c) == "Nd" else c for c in p)
        parts[i] = ordinal.sub("o", p)
    return "".join(parts)


# ---------------------------------------------------------------------------------------------------- families.py
MIN_FORMS = 30
EXCLUDING = ["context", "url_or_code", "multiple", "relative", "non_gregorian"]

T = r"(?:[T ]|t)9{1,2}:99(?::99(?:\.9{1,9})?)?"
Z = r"(?:Z|z| Z| ?UTC| ?GMT| ?[+-]99:?99(?: UTC)?|[+-]99)?"
CLEAN = re.compile(rf"^(?:9999-9{{1,2}}-9{{1,2}}(?:{T}{Z})?|99999999(?:T999999(?:Z|[+-]9999)?)?)$")
STRICT = re.compile(r"^-?9{4,}-99-99(?:T99:99(?::99(?:\.9+)?)?(?:Z|[+-]99:99)?)?$")
SEP = re.compile(rf"^9999(?P<s>[/.])9{{1,2}}(?P=s)9{{1,2}}(?:{T}{Z})?$")


def iso_class(form: str) -> str:
    """
    :param form: digit-masked form
    :return: "strict", "A" (clean ISO variant: a control), "B" (Y-M-D numbers with / or .), "C" (broken ISO) or "D"
        (not year first) for a form the reader called canonical or near-canonical
    """
    if STRICT.match(form):
        return "strict"
    if CLEAN.match(form):
        return "A"
    if SEP.match(form):
        return "B"
    if not re.match(r"^-?9999", form):
        return "D"
    return "C"


NAME = re.compile(r"MMMM|MMM|EEEE|EEE")
TIME = re.compile(r"9{1,2}\s*[:時시]\s*99|9{1,2}\s?h\s?99")      # not "." : 27.09.2020 is a date
ZONE = re.compile(r"(?<=9)\s?[Zz]$|:99(?:\.9+)?\s?[+\-−]\s?9{1,2}(?::?99)?|(?<![A-Za-z])z(?![A-Za-z])|[+\-−]99:99|GMT|UTC")
CJK = re.compile(r"[年月日년월일]")


def date_class(fs: str, date: str, iso) -> str:
    """
    :param fs: field skeleton (MMMM, MMM, EEEE, EEE, a, z, 9 for digits, o for ordinals)
    :param date: the reader's date completeness
    :param iso: the near-canonical class (B, C, D) or None
    :return: the date class
    """
    if date == "none":
        return "no date"
    if date == "partial":
        return "partial date"
    if iso == "C":
        return "broken ISO"
    if CJK.search(fs):
        return "CJK numeric"
    body = TIME.sub(" ", fs)                                   # drop times so their digits do not read as date fields
    toks = re.findall(r"MMMM|MMM|9+", NAME.sub(lambda m: m.group(0) if m.group(0).startswith("M") else " ", body))
    if any(t.startswith("M") for t in toks):
        m = next(i for i, t in enumerate(toks) if t.startswith("M"))
        nums = [t for t in toks if not t.startswith("M")]
        before = [t for t in toks[:m] if not t.startswith("M")]
        if before and len(before[0]) >= 3:
            return "name Y-M-D"
        if before:
            return "name D-M-Y"
        return "name M-D-Y" if nums else "name other"
    groups = [len(t) for t in toks]
    if not groups:
        return "numeric other"
    if groups[0] >= 4 or groups[0] == 8:
        return "numeric Y-M-D"
    if len(groups) >= 3 and groups[2] >= 4:
        return "numeric year last"
    if len(groups) >= 3 and max(groups[:3]) <= 2:
        return "numeric short year"
    return "numeric other"


def family(fs: str, example: str, labels: dict, iso) -> str:
    """
    :param fs: field skeleton
    :param example: the form's most frequent real string
    :param labels: the reader's labels for the form
    :param iso: near-canonical class or None
    :return: the family name before merging
    """
    d = date_class(fs, labels["date"], iso)
    parts = [d]
    if d.startswith("name") or (d == "partial date" and re.search("MMM", fs)):
        latin = all(unicodedata.name(c, "").startswith("LATIN") for c in example if c.isalpha())
        parts.append("Latin" if latin else "non-Latin")
    if re.search("EEE", fs):
        parts.append("weekday")
    has_time = labels["has_time"] or bool(TIME.search(fs))
    parts.append("12h" if has_time and re.search(r"(?<![A-Za-z])a(?![A-Za-z])", fs) else "24h" if has_time else "no time")
    if ZONE.search(fs):
        parts.append("zone")
    return " | ".join(parts)


def _load(d: str, name: str) -> dict:
    return {r["sk_id"]: r for r in map(json.loads, open(path.join(d, name), encoding="utf-8"))}


def families(d: str) -> dict:
    """
    :param d: a purity directory: skeletons.jsonl, skeletons_v2.jsonl, gemma_purity.jsonl, rules_purity.jsonl
    :return: {sk_id: row} for the forms in the pure pool, with family and iso class
    """
    units, fsk, gemma, rules = (_load(d, "skeletons.jsonl"), _load(d, "skeletons_v2.jsonl"),
                                _load(d, "gemma_purity.jsonl"), _load(d, "rules_purity.jsonl"))
    out = {}
    for i, g in gemma.items():
        if any(g[k] for k in EXCLUDING) or rules[i]["placeholder"] or rules[i]["epoch"]:
            continue
        if g["date"] == "none" and not g["has_time"]:            # neither a date nor a time: not a datetime
            continue
        iso = iso_class(units[i]["skeleton"]) if (g["canonical"] or g["near_canonical"]) else None
        if iso in ("strict", "A"):
            continue
        if canonical_form(units[i]["skeleton"]):                 # the year alone: canonical ISO 8601 once trimmed
            continue
        fs = fsk[i]["field_skeleton"]
        out[i] = {"sk_id": i, "form": units[i]["skeleton"], "field_skeleton": fs, "example": units[i]["example"],
                  "n_occ": units[i]["n_occ"], "iso_class": iso, "date": g["date"], "has_time": g["has_time"],
                  "family_raw": family(fs, units[i]["example"], g, iso)}
    # merge small families into their date class's "other"
    n = Counter(r["family_raw"] for r in out.values())
    for r in out.values():
        r["family"] = r["family_raw"] if n[r["family_raw"]] >= MIN_FORMS else r["family_raw"].split(" | ")[0] + " | other"
    n2 = Counter(r["family"] for r in out.values())
    for r in out.values():                                      # an "other" family still too small joins "rare"
        if n2[r["family"]] < MIN_FORMS:
            r["family"] = "rare"
    return out


def clean_iso(d: str) -> list:
    """
    :param d: a purity directory
    :return: [{"sk_id", "form"}] of the clean ISO variants (class A) under the pure pool's other exclusions, the
        scored-apart control stratum
    """
    units, gemma, rules = _load(d, "skeletons.jsonl"), _load(d, "gemma_purity.jsonl"), _load(d, "rules_purity.jsonl")
    out = []
    for i, g in gemma.items():
        if any(g[k] for k in EXCLUDING) or rules[i]["placeholder"] or rules[i]["epoch"]:
            continue
        if g["date"] == "none" and not g["has_time"]:
            continue
        if (g["canonical"] or g["near_canonical"]) and iso_class(units[i]["skeleton"]) == "A":
            out.append({"sk_id": i, "form": units[i]["skeleton"]})
    return out
