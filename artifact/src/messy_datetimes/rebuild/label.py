"""
label.py: the labels of a tier (section "Labelling and validation"), the paper's bronze pipeline (full/bronze/) and the
scorer's rules, in its order:

    1. first reading   the reader (Gemma 4 31B, temperature 0) writes the moment each string denotes in ISO 8601, or
                       NONE, with a certainty flag (READING_PROMPT); a reply that does not validate is a failure, and
                       failures are read again, up to --passes passes            (read_reference.py)
    2. raw re-reading  a string that failed every pass is read once more and the reply kept verbatim (read_raw.py)
    3. format repair   the verbatim reply's format only, never its reading: fences, trailing text, +YYYY, HH:MM, Z and
                       +HHMM offsets, a date-only offset; still not ISO 8601 -> unlabelled (rescue_bronze.py)
    4. second reading  the second reader (Claude Opus 5.5, effort low, the same prompt) on the unlabelled strings
                       (claude_reference.py, apply_claude_bronze.py), and with second_on uncertain also on the readings
                       the reader flagged as guessed, whose label it then gives (the sample's procedure)
    5. carried labels  a string of a kept tier (--keep-labels-from silver) takes that tier's label, so the tiers never
                       disagree on a string; the kept tier's second readings and hand checks carry over by input string
    6. the rules       the RFC 3339 midnight-offset rule, then the conventions of section "Labelling and validation" (rules.convention)
    7. exclusions      unlabelled, sentinel, placeholder, order-ambiguous, clean ISO control (rules.exclusion)

Each stage writes its file in the work directory and skips the rows it already holds, so a run resumes, and a stage's
recorded outputs (the paper's) can be given instead of an endpoint (seed_* functions). The tier is written in the
release's layout (tiers.py), with label_source gemma | claude_broken_template | claude | hand | rule:<name> | null.
"""
import gzip
import json
import re
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from os import path

from messy_datetimes import rules

READING_PROMPT = """You read a date or datetime string taken from a web page's date field and write the single moment it \
denotes in ISO 8601. Conventions:
- Date and time: YYYY-MM-DDTHH:MM:SS (seconds :00 when not shown). Keep a fraction of a second exactly as displayed \
(.5 stays .5).
- Date without a time: YYYY-MM-DD.
- Time zone: when the string carries one, append it as an offset +HH:MM or -HH:MM. Z, UTC and GMT are +00:00. A zone \
abbreviation takes its standard offset (CET +01:00, CEST +02:00, EST -05:00, EDT -04:00, PST -08:00, PDT -07:00, \
MSK +03:00, WIB +07:00, ...). Do not convert the time; never add a zone the string does not show.
- 12-hour clock: 12 AM is 00, 12 PM is 12.
- Two-digit years: 00-69 are 2000-2069, 70-99 are 1970-1999.
- Answer NONE when the string does not give a complete calendar date (day, month and year), for example a time alone, \
a month and year, a day and month without a year, or a weekday alone.
- A malformed string (stray characters, unusual separators, a broken offset) is read the way its author evidently \
meant it when exactly one reading is plausible; otherwise answer NONE.
- Day and month order follows the format's convention and the page language.
Set "certain" to false whenever you had to guess (an ambiguous zone abbreviation, an unclear field order, a malformed \
part). Reply with exactly one JSON object and nothing else: {"answer": "<ISO 8601 or NONE>", "certain": true/false}."""

ISO = re.compile(r"^(NONE|-?\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}(\.\d+)?([+-]\d{2}:\d{2})?)?)$")
DATE_OFFSET = re.compile(r"^(-?\d{4}-\d{2}-\d{2})(?:Z|[+-]\d{2}:\d{2})$")


def user_message(row: dict) -> str:
    """the reader's user message: the string JSON-escaped, and the page language when known"""
    user = "String (JSON-escaped): " + json.dumps(row["input"], ensure_ascii=False)
    if row.get("lang"):
        user += "\nPage language: " + row["lang"]
    return user


def reading_request(row: dict, max_tokens: int = 120) -> dict:
    return {"temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": READING_PROMPT}, {"role": "user", "content": user_message(row)}]}


def parse_reading(text: str) -> dict:
    """
    :param text: the reader's reply
    :return: {"answer", "certain"}; raises ValueError on a reply that does not validate (read_reference.py)
    """
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    out = json.loads(text)
    if isinstance(out, dict) and isinstance(out.get("answer"), str):
        # ISO 8601 has no offset on a calendar date: a date-only answer keeps the date ("2020-09-19+00:00")
        out["answer"] = DATE_OFFSET.sub(r"\1", out["answer"].strip())
    if not isinstance(out, dict) or set(out) != {"answer", "certain"} or not isinstance(out["certain"], bool) \
            or not isinstance(out["answer"], str) or not ISO.match(out["answer"]):
        raise ValueError(f"invalid reply {text[:100]!r}")
    return out


# ---------------------------------------------------------------------------------------------------- 3. format repair
def parse_raw(raw):
    """the first JSON object of a verbatim reply, fences and trailing text dropped; (None, why) when there is none"""
    if raw is None:
        return None, "empty reply"
    t = raw.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t[3:]
        t = t.rsplit("```", 1)[0]
    t = t.strip()
    try:
        return json.loads(t), None
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*?\}", t, re.S)
    if not m:
        return None, "no JSON object"
    try:
        return json.loads(m.group(0)), "trailing text dropped"
    except json.JSONDecodeError:
        return None, "unparseable JSON"


def repair(a: str):
    """format repairs of an answer string; returns (answer, [rules])"""
    applied = []
    a = a.strip()
    if re.match(r"^\+(\d{4}-)", a):
        a = a[1:]; applied.append("expanded year + dropped")
    m = re.match(r"^(-?\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$", a)
    if m:
        a = m.group(1) + ":00" + (m.group(2) or "") + (m.group(3) or ""); applied.append("seconds :00 added")
    m = re.match(r"^(-?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)Z$", a)
    if m:
        a = m.group(1) + "+00:00"; applied.append("Z to +00:00")
    m = re.match(r"^(-?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)([+-]\d{2})(\d{2})$", a)
    if m:
        a = m.group(1) + m.group(2) + ":" + m.group(3); applied.append("offset +HHMM to +HH:MM")
    m = re.match(r"^(-?\d{4}-\d{2}-\d{2})(?:Z|[+-]\d{2}:?\d{2})$", a)
    if m:
        a = m.group(1); applied.append("date-only offset dropped")
    return a, applied


def unlabelled_class(a) -> str:
    """why a repaired answer is still no ISO 8601"""
    if a is None:
        return "no answer field"
    if re.search(r"\.S+", a) or re.search(r"\.%L", a) or re.search(r"\.\+", a) or re.search(r"\.$", a):
        return "fraction placeholder (.SSS, .%L)"
    if re.search(r"T\d{2}:\d{2}:\d{3}", a):
        return "three-digit seconds"
    if re.match(r"^[+-]?\d{5,}", a):
        return "five-digit year"
    if re.search(r"[+-]\d{5}$", a):
        return "offset in seconds"
    if re.search(r"[+-]\d{2}:\d{2}:\d{2}$", a):
        return "offset repeats the time"
    return "other"


def rescue(raw_row: dict):
    """
    :param raw_row: a raw re-reading {row_id, input, lang, raw}
    :return: ("rescued", {row_id, answer, certain, rule}) or ("unlabelled", {row_id, input, lang, raw, answer_raw, class})
    """
    obj, note = parse_raw(raw_row["raw"])
    a = obj.get("answer") if isinstance(obj, dict) else None
    certain = obj.get("certain") if isinstance(obj, dict) else None
    if isinstance(a, str):
        a2, applied = repair(a)
        if note:
            applied = [note] + applied
        if ISO.match(a2) and isinstance(certain, bool):
            return "rescued", {"row_id": raw_row["row_id"], "answer": a2, "certain": certain,
                               "rule": "; ".join(applied) or "valid on re-read"}
    return "unlabelled", {"row_id": raw_row["row_id"], "input": raw_row["input"], "lang": raw_row.get("lang", ""),
                          "raw": raw_row["raw"], "answer_raw": a, "class": unlabelled_class(a if isinstance(a, str) else None)}


# ---------------------------------------------------------------------------------------------------- the work directory
def _read(f):
    return [json.loads(l) for l in open(f, encoding="utf-8")] if path.exists(f) else []


class Work:
    """the label run's work directory: one file per stage, appended to, so a run resumes"""

    def __init__(self, d: str):
        self.d = d
        self.first = path.join(d, "first_reading.jsonl")
        self.first_failures = path.join(d, "first_reading_failures.jsonl")
        self.raw = path.join(d, "raw_reading.jsonl")
        self.second = path.join(d, "second_reading.jsonl")

    def first_readings(self) -> dict:
        """{row_id: {answer, certain}}: the first valid reading of each row (a later duplicate must agree)"""
        read, conflicts = {}, 0
        for r in _read(self.first):
            if r["row_id"] in read:
                conflicts += (read[r["row_id"]]["answer"], read[r["row_id"]]["certain"]) != (r["answer"], r["certain"])
                continue
            read[r["row_id"]] = r
        self.conflicts = conflicts
        return read


def seed(src_files, dest: str) -> int:
    """append recorded readings (the paper's reader outputs) to a stage file; returns the rows added"""
    n = 0
    with open(dest, "a", encoding="utf-8") as fo:
        for f in src_files:
            src = gzip.open(f, "rt", encoding="utf-8") if str(f).endswith(".gz") else open(f, encoding="utf-8")
            for line in src:
                fo.write(line if line.endswith("\n") else line + "\n"); n += 1
    return n


def _pool(fn, rows, workers, out_file, log, what):
    """run fn(row) -> record over rows with a thread pool, appending each record to out_file; failures are counted"""
    lock, failed, done = threading.Lock(), Counter(), 0
    with open(out_file, "a", encoding="utf-8") as f, ThreadPoolExecutor(workers) as pool:
        futures = {pool.submit(fn, r): r for r in rows}
        for fut in as_completed(futures):
            r = futures[fut]
            try:
                rec = fut.result()
            except Exception as e:                  # a failure is reported and left for the next pass, never a reading
                failed[type(e).__name__] += 1
                if failed.total() <= 20:
                    log(f"  {what} {r['row_id']}: {type(e).__name__}: {str(e)[:120]}")
                continue
            with lock:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
                done += 1
                if done % 10000 == 0:
                    log(f"  {what}: {done}/{len(rows)}")
    return done, failed


def first_reading(rows, work: Work, reader, workers: int, passes: int, log) -> dict:
    """stage 1: up to `passes` passes of the strict reader over the rows without a valid reading (a row with a raw
    re-reading has had its passes)"""
    given_up = {r["row_id"] for r in _read(work.raw)}            # past the passes already: re-read verbatim
    for k in range(1, passes + 1):
        done = work.first_readings()
        todo = [r for r in rows if r["row_id"] not in done and r["row_id"] not in given_up]
        if not todo:
            break
        if reader is None:                         # recorded readings only: the rest goes to the raw re-reading
            log(f"first reading: {len(todo)} strings without a valid reading ({len(done)} read)")
            break
        log(f"first reading, pass {k}: {len(todo)} strings ({len(done)} read)")
        _pool(lambda r: {"row_id": r["row_id"], **parse_reading(reader.text(reading_request(r)))}, todo, workers,
              work.first, log, "first reading")
    return work.first_readings()


def raw_reading(rows, work: Work, reader, workers: int, log) -> dict:
    """stage 2: the strings without a first reading, read once more, the reply kept verbatim"""
    read = work.first_readings()
    have = {r["row_id"] for r in _read(work.raw)}
    todo = [r for r in rows if r["row_id"] not in read and r["row_id"] not in have]
    if todo:
        if reader is None:
            raise SystemExit(f"{len(todo)} failed strings have no raw re-reading: give --reader-url")
        log(f"raw re-reading: {len(todo)} strings")

        def one(r):
            rep = reader.complete(reading_request(r, max_tokens=200))
            ch = rep.get("choices") or []
            return {"row_id": r["row_id"], "input": r["input"], "lang": r.get("lang", ""),
                    "raw": ch[0]["message"]["content"] if ch else None,
                    "finish": ch[0].get("finish_reason") if ch else None, "n_choices": len(ch)}
        _pool(one, todo, workers, work.raw, log, "raw re-reading")
    return {r["row_id"]: r for r in _read(work.raw)}


def second_reading(unlabelled: dict, work: Work, second, workers: int, log) -> dict:
    """stage 4: the second reader on the strings the first left unlabelled (why = unlabelled:<class>) or flagged as
    guessed (why = uncertain)"""
    have = {r["row_id"] for r in _read(work.second)}
    todo = [u for rid, u in unlabelled.items() if rid not in have]
    if todo and second is not None:
        log(f"second reading: {len(todo)} strings")

        def one(u):
            out = second.read(READING_PROMPT, user_message(u))
            if "failed" not in out:
                out["answer"] = DATE_OFFSET.sub(r"\1", out["answer"].strip())
                if not ISO.match(out["answer"]):
                    out = {**{k: v for k, v in out.items() if k not in ("answer", "certain")}, "failed": "invalid",
                           "raw": out["answer"]}
            return {"row_id": u["row_id"], "why": u.get("why") or "unlabelled:" + u["class"], **out}
        _pool(one, todo, min(workers, 8), work.second, log, "second reading")
    return {r["row_id"]: r for r in _read(work.second)}


# ---------------------------------------------------------------------------------------------------- the tier
def uncertain_readings(rows, first: dict) -> dict:
    """{row_id: row} of the strings whose first reading is flagged as guessed: the second reader's input under
    second_on uncertain"""
    return {r["row_id"]: {"row_id": r["row_id"], "input": r["input"], "lang": r.get("lang", ""), "why": "uncertain"}
            for r in rows if r["row_id"] in first and first[r["row_id"]]["certain"] is False}


def statuses(rows, first: dict, raw: dict, second: dict) -> dict:
    """
    :return: {row_id: {answer, certain, status (ok | rescued | claude | second | unlabelled), ...}}, the bronze tier
        file's reading of each row (finalize_bronze.py, apply_claude_bronze.py); second = a guessed first reading the
        second reader replaced (the first stays in "first")
    """
    out = {}
    for r in rows:
        rid = r["row_id"]
        if rid in first:
            s = second.get(rid)
            if s is not None and s.get("why") == "uncertain" and "failed" not in s:
                out[rid] = {"answer": s["answer"], "certain": True, "status": "second", "first": first[rid]["answer"]}
            else:
                out[rid] = {"answer": first[rid]["answer"], "certain": first[rid]["certain"], "status": "ok"}
            continue
        if rid not in raw:
            out[rid] = {"answer": None, "certain": None, "status": "unlabelled", "class": "not read"}
            continue
        kind, x = rescue(raw[rid])
        if kind == "rescued":
            out[rid] = {"answer": x["answer"], "certain": x["certain"], "status": "rescued", "rule": x["rule"]}
            continue
        s = second.get(rid)
        if s is not None and "failed" not in s:
            out[rid] = {"answer": s["answer"], "certain": s["certain"], "status": "claude", "gemma_raw": x["raw"]}
        else:
            out[rid] = {"answer": None, "certain": None, "status": "unlabelled", "raw": x["raw"], "class": x["class"]}
    return out


def unlabelled_after_rescue(rows, first: dict, raw: dict) -> dict:
    """{row_id: unlabelled row} of the strings neither read nor rescued: the second reader's input"""
    out = {}
    for r in rows:
        if r["row_id"] in first or r["row_id"] not in raw:
            continue
        kind, x = rescue(raw[r["row_id"]])
        if kind == "unlabelled":
            out[r["row_id"]] = x
    return out


SOURCE = {"ok": "gemma", "rescued": "gemma", "claude": "claude_broken_template", "second": "claude", "unlabelled": None}


def source_names(reader_model: str) -> dict:
    """SOURCE with the reader's own name: gemma for the paper's reader (any Gemma 4 31B name), else the served model's
    name, so a tier labelled by another reader says so"""
    name = "gemma" if re.search(r"gemma-?4-?31b", reader_model.lower()) else reader_model.split("/")[-1]
    return {**SOURCE, "ok": name, "rescued": name}


def hard_case(s: str):
    """the hard-case pattern of section "Labelling and validation" the string matches, or None"""
    from messy_datetimes.rebuild.hard_cases import PATTERNS
    return next((key for key, _, _, _, rule in PATTERNS if rule(s)), None)


def tier_rows(rows, reading: dict, kept: dict = None, tasks: dict = None, source_names: dict = None,
              by_input_extra: dict = None):
    """
    :param rows: the tier's strings: row_id, value (verbatim), input (what the reader read), lang, sk_id, family, n_occ
    :param reading: statuses()
    :param kept: {value: kept-tier row} of the tiers whose labels stand (--keep-labels-from)
    :param tasks: {family: parsing | abstention} taken from a kept tier; other families by their NONE share of records
    :param source_names: {status: label_source} (SOURCE)
    :param by_input_extra: {input: (label, claude | hand)}: further second readings and hand checks by input string
        (the sample rounds' readings of strings outside the kept tiers)
    :yield: rows in the release's layout
    """
    kept = kept or {}
    names = source_names or SOURCE
    by_input = {}                                # the kept tiers' second readings and hand checks, by input string
    for k in kept.values():
        if k.get("label_source") in ("claude", "hand"):
            by_input[k["input"]] = (k["label"], k["label_source"])
    for s, (lab, src) in (by_input_extra or {}).items():        # a hand check stands over a second reading
        if by_input.get(s, (None, None))[1] != "hand":
            by_input[s] = (lab, src)
    none_occ, all_occ = defaultdict(float), defaultdict(float)
    for r in rows:
        all_occ[r["family"]] += r["n_occ"]
        none_occ[r["family"]] += r["n_occ"] * (reading[r["row_id"]]["answer"] == "NONE")
    task_of = {f: (tasks or {}).get(f) or ("abstention" if none_occ[f] / all_occ[f] > 0.5 else "parsing") for f in all_occ}
    for r in rows:
        x = reading[r["row_id"]]
        value = r["value"]
        s = rules.system_input(value)
        label, certain, src, first = x["answer"], x["certain"], names[x["status"]], x.get("first", x["answer"])
        kv = kept.get(value)
        if kv and kv["label"] is not None:       # a string of a kept tier carries its label
            label, certain, src = kv["label"], kv["label_certain"], kv["label_source"]
        else:
            if s in by_input and by_input[s][1] == "claude":
                label, certain, src = by_input[s][0], True, "claude"
            cut = rules.midnight_offset_cut(s, label) if label else None
            if cut:
                label, src = cut, "rule:midnight_offset"
            c = rules.convention(s, label) if label else None
            if c:
                label, src = c[1], f"rule:{rules.RULE_NAME[c[0]]}"
            if s in by_input and by_input[s][1] == "hand":
                label, certain, src = by_input[s][0], True, "hand"
        yield {"id": r["row_id"], "value": value, "input": s, "label": label, "label_certain": certain,
               "label_source": src, "first_reading": first, "family": r["family"], "task": task_of[r["family"]],
               "pattern_id": r["sk_id"], "language": r.get("lang") or "", "records": r["n_occ"],
               "hard_case": hard_case(s), "excluded": rules.exclusion(s, label, r["family"])}


def write_tier(rows, dest: str) -> Counter:
    """write rows as gzipped JSONL; returns the label sources"""
    c = Counter()
    with gzip.open(dest, "wt", encoding="utf-8", compresslevel=9) as g:
        for r in rows:
            c[r["label_source"]] += 1
            g.write(json.dumps(r, ensure_ascii=False) + "\n")
    return c
