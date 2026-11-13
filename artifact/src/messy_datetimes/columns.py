"""
columns.py: the draws of `messy-datetimes columns`, the column tier (format once, parse many).

The pool records no page or host, so a column is drawn, not found: a column is (m, scope, seed), m formats drawn on
their records and up to 1,100 of their strings drawn on theirs. The number of formats m and the scope are controlled
factors; the mix of a real web column is not measured, and the sweep over m brackets it.

The frame. A bronze string is usable when it has a label, the label is certain (label_certain) and it does not leave
the benchmark at scoring (excluded is null). Strings are distinct by input (the string a system reads): bronze values
that differ only in padding are one input, with their records summed. Everything else counts as excluded, by reason
(uncertain, order_ambiguous, placeholder, unlabelled, ...), in records and in distinct strings.

A cell is (m, scope, minimum inputs of the first format). For each of its columns:

    first format    drawn inside one family (the stratum) on records, among the formats with at least --min-inputs
                    usable inputs (11 by default: ten held-out strings and one prompt string)
    other formats   m - 1 more, drawn on records among the formats with a usable input, inside the first format's
                    family (scope same) or across all families (scope any); a family with fewer formats gives fewer
    strings         up to 1,100 distinct usable inputs of the m formats, drawn on records (Efraimidis-Spirakis); a
                    seeded shuffle puts them in order: the first 100 are held out (half of them below 200, never
                    fewer than 10), the rest (up to 1,000) are the prompt strings, and k prompt strings are the first
                    k of that order. A column enters a k only with at least k prompt strings: k is never capped

Strata: every family with an available first format gets one column, the remaining columns go to families in
proportion to their records (largest remainder), never more columns than the family has available first formats. A
column weighs its family's share of the cell's records, shared equally by the family's columns, so the weights of a
cell sum to 1 (column_weight); pool_share is the same share of the whole pool's records, so the columns of a cell that
enter a k show what share of the pool's occurrences that k represents. Inside a column the strings are drawn in
proportion to records, so each string weighs the same; a column's held-out count weighs it in the bootstrap.

m = 1 has no scope: its cell is two independent draws of 120 columns, with the seed and the seed + 1 (each column
keeps its seed: the two halves replicate each other). The uniforms of a draw come from generators seeded by the
BLAKE2b hash of what is drawn (the cell, the seed, the family, the column), so one column redraws alone.
"""
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

SEED = 20261101
MS, SCOPES = (1, 2, 3, 10), ("same", "any")
COLUMNS_PER_CELL, STRINGS, HELD_OUT, MIN_HELD_OUT = 120, 1100, 100, 10
FIRST_MIN_INPUTS, FULL_K_MIN_INPUTS = MIN_HELD_OUT + 1, 1100     # the default cells; the m = 1, k = 1,000 cell
NO_SCOPE = "none"                                                  # m = 1


def held_out_size(n: int) -> int:
    """held-out strings of a column of n drawn strings: 100, half of them below 200, never fewer than 10"""
    return max(MIN_HELD_OUT, min(HELD_OUT, n // 2))


def generator(*key) -> np.random.Generator:
    """a generator seeded by the BLAKE2b-64 hash of key: the same key, the same uniforms"""
    h = hashlib.blake2b(json.dumps(key, ensure_ascii=False).encode(), digest_size=8).digest()
    return np.random.default_rng(int.from_bytes(h, "big"))


def es_draw(rng: np.random.Generator, weights: np.ndarray, k: int) -> np.ndarray:
    """indices of k items drawn without replacement in proportion to weights (Efraimidis-Spirakis), in draw order"""
    weights = np.asarray(weights, dtype=float)
    if k >= len(weights):
        k = len(weights)
    log_keys = np.log(rng.random(len(weights))) / weights
    return np.argsort(-log_keys, kind="stable")[:k]


@dataclass
class Format:
    pattern_id: int
    family: str
    inputs: List[str] = field(default_factory=list)          # usable inputs, sorted
    input_records: np.ndarray = field(default_factory=list)  # records of each input (an array once built)
    input_ids: List[str] = field(default_factory=list)        # the bronze id of each input's heaviest value
    records: float = 0.0                                       # all the format's records, usable or not
    excluded_records: Dict[str, float] = field(default_factory=lambda: defaultdict(float))
    excluded_strings: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    strings: int = 0                                           # all its distinct inputs


def exclusion_reason(row: dict) -> Optional[str]:
    """why a bronze string cannot enter a column, or None when it is usable"""
    if row["excluded"]:
        return row["excluded"]
    if row["label"] is None:
        return "unlabelled"
    if not row.get("label_certain"):
        return "uncertain"
    return None


class ColumnFrame:
    """the usable inputs of every format, from the bronze rows, and what was excluded"""

    def __init__(self, bronze_rows: Iterable[dict]):
        by_input: Dict[int, Dict[str, list]] = defaultdict(dict)       # pattern_id -> input -> [records, id, best]
        excluded_inputs: Dict[int, Dict[str, str]] = defaultdict(dict)
        self.formats: Dict[int, Format] = {}
        for r in bronze_rows:
            pid = r["pattern_id"]
            f = self.formats.get(pid)
            if f is None:
                f = self.formats[pid] = Format(pid, r["family"])
            f.records += r["records"]
            reason = exclusion_reason(r)
            if reason:
                f.excluded_records[reason] += r["records"]
                excluded_inputs[pid].setdefault(r["input"], reason)
                continue
            cur = by_input[pid].get(r["input"])
            if cur is None:
                by_input[pid][r["input"]] = [r["records"], r["id"], r["records"]]
            else:
                cur[0] += r["records"]
                if r["records"] > cur[2]:
                    cur[1], cur[2] = r["id"], r["records"]
        for pid, f in self.formats.items():
            usable = by_input.get(pid, {})
            for s in sorted(usable):
                f.inputs.append(s)
                f.input_records.append(usable[s][0])
                f.input_ids.append(usable[s][1])
            for s, reason in excluded_inputs.get(pid, {}).items():
                if s not in usable:
                    f.excluded_strings[reason] += 1
            f.strings = len(usable) + sum(f.excluded_strings.values())
            f.input_records = np.array(f.input_records, dtype=float)
        self.family_records: Dict[str, float] = defaultdict(float)
        for f in self.formats.values():
            self.family_records[f.family] += f.records
        self.total_records = sum(self.family_records.values())

    def available(self, min_inputs: int) -> List[Format]:
        """formats with at least min_inputs usable inputs, by pattern_id"""
        return sorted((f for f in self.formats.values() if len(f.inputs) >= min_inputs), key=lambda f: f.pattern_id)


def allocate(n: int, family_records: Dict[str, float], capacity: Dict[str, int]) -> Dict[str, int]:
    """
    :param n: columns in the cell
    :param family_records: records of each family with an available first format
    :param capacity: available first formats of each family (a family never gets more columns)
    :return: columns per family: one each, the rest in proportion to records by largest remainder
    """
    fams = sorted(family_records)
    alloc = {f: 1 for f in fams}
    left = n - len(fams)
    while left > 0:
        open_fams = [f for f in fams if alloc[f] < capacity[f]]
        if not open_fams:
            break
        total = sum(family_records[f] for f in open_fams)
        quota = {f: left * family_records[f] / total for f in open_fams}
        whole = {f: int(q) for f, q in quota.items()}
        if sum(whole.values()) == 0:                     # hand out the largest remainders, one each
            for f in sorted(open_fams, key=lambda f: (-(quota[f] - whole[f]), f))[:left]:
                whole[f] += 1
        for f in open_fams:
            give = min(whole[f], capacity[f] - alloc[f], left)
            alloc[f] += give
            left -= give
    return alloc


@dataclass
class Column:
    column_id: str
    m: int
    scope: str
    seed: int
    min_inputs: int
    family: str                                   # the first format's family (the stratum)
    formats: List[int]                            # pattern ids, the first format first
    held_out: List[Tuple[int, int]]               # (pattern_id, index into the format's inputs)
    prompt: List[Tuple[int, int]]                 # in prompt order: k strings = the first k
    weight: float = 0.0                           # the family's share of the cell's records, per column
    pool_share: float = 0.0                       # the family's share of the pool's records, per column


def cell_name(m: int, scope: str, min_inputs: int) -> str:
    return (f"m{m}" if m == 1 else f"m{m}-{scope}") + (f"-min{min_inputs}" if min_inputs != FIRST_MIN_INPUTS else "")


def draw_column(frame: ColumnFrame, first: Format, m: int, scope: str, seed: int, min_inputs: int, column_id: str,
                others_pool: Sequence[Format]) -> Column:
    key = ("columns", seed, m, scope, min_inputs, column_id)
    formats = [first]
    if m > 1:
        pool = [f for f in others_pool if f.pattern_id != first.pattern_id
                and (scope == "any" or f.family == first.family)]
        if pool:
            idx = es_draw(generator(*key, "formats"), np.array([f.records for f in pool]), m - 1)
            formats += [pool[i] for i in idx]
    weights = np.concatenate([f.input_records for f in formats])
    starts = np.cumsum([0] + [len(f.inputs) for f in formats])
    which = es_draw(generator(*key, "strings"), weights, STRINGS)
    fi = np.searchsorted(starts, which, side="right") - 1
    drawn = [(formats[a].pattern_id, int(b - starts[a])) for a, b in zip(fi, which)]
    order = generator(*key, "order").permutation(len(drawn))
    drawn = [drawn[i] for i in order]
    if len(drawn) <= MIN_HELD_OUT:
        raise ValueError(f"{column_id}: {len(drawn)} strings, fewer than {MIN_HELD_OUT} held out and one prompt string")
    h = held_out_size(len(drawn))
    return Column(column_id, m, scope, seed, min_inputs, first.family, [f.pattern_id for f in formats],
                  drawn[:h], drawn[h:])


def draw_cell(frame: ColumnFrame, m: int, scope: str, seed: int = SEED, n: int = COLUMNS_PER_CELL,
              min_inputs: int = FIRST_MIN_INPUTS) -> List[Column]:
    """the columns of one draw of a cell (one seed), in family order, weighted (weights sum to 1)"""
    if m == 1:
        scope = NO_SCOPE
    firsts = defaultdict(list)
    for f in frame.available(min_inputs):
        firsts[f.family].append(f)
    others_pool = frame.available(1)
    alloc = allocate(n, {fam: frame.family_records[fam] for fam in firsts}, {fam: len(v) for fam, v in firsts.items()})
    cell_records = sum(frame.family_records[fam] for fam in firsts)
    name, columns = cell_name(m, scope, min_inputs), []
    for fam in sorted(firsts):
        cands = firsts[fam]
        idx = es_draw(generator("columns", seed, m, scope, min_inputs, "first", fam),
                      np.array([f.records for f in cands]), alloc[fam])
        for j, i in enumerate(idx):
            col = draw_column(frame, cands[i], m, scope, seed, min_inputs, f"{name}-s{seed}-{len(columns) + 1:03d}",
                              others_pool)
            col.weight = frame.family_records[fam] / cell_records / alloc[fam]
            col.pool_share = frame.family_records[fam] / frame.total_records / alloc[fam]
            columns.append(col)
    return columns


def cell_seeds(m: int, seed: int, min_inputs: int = FIRST_MIN_INPUTS) -> Tuple[int, ...]:
    """the seeds of a cell's draws: two for the m = 1 cell (240 columns), one otherwise (also m = 1 at 1,100 inputs)"""
    return (seed, seed + 1) if m == 1 and min_inputs == FIRST_MIN_INPUTS else (seed,)


def paper_cells() -> List[Tuple[int, str, int]]:
    """the cells of the paper's column tier: m = 1, m x scope, and m = 1 on formats that fill k = 1,000 (one seed)"""
    return ([(1, NO_SCOPE, FIRST_MIN_INPUTS)] + [(m, s, FIRST_MIN_INPUTS) for m in MS[1:] for s in SCOPES]
            + [(1, NO_SCOPE, FULL_K_MIN_INPUTS)])


def describe_column(frame: ColumnFrame, col: Column) -> dict:
    """one column's descriptives: sizes, formats present, dominant share, exclusions"""
    prompt_formats = defaultdict(int)
    for p, _ in col.prompt:
        prompt_formats[p] += 1
    formats = [frame.formats[p] for p in col.formats]
    records = sum(f.records for f in formats)
    excl_rec, excl_str = defaultdict(float), defaultdict(int)
    for f in formats:
        for k, v in f.excluded_records.items():
            excl_rec[k] += v
        for k, v in f.excluded_strings.items():
            excl_str[k] += v
    strings = sum(f.strings for f in formats)
    return {"column_id": col.column_id, "cell": cell_name(col.m, col.scope, col.min_inputs), "m": col.m,
            "m_drawn": len(col.formats), "scope": col.scope, "seed": col.seed, "family": col.family,
            "families": len({f.family for f in formats}), "formats": col.formats, "weight": col.weight,
            "pool_share": col.pool_share,
            "usable_inputs": sum(len(f.inputs) for f in formats), "held_out": len(col.held_out),
            "prompt": len(col.prompt), "prompt_formats": len(prompt_formats),
            "dominant_share": max(prompt_formats.values()) / len(col.prompt) if col.prompt else None,
            "records": records, "strings": strings,
            "excluded_records": dict(excl_rec), "excluded_strings": dict(excl_str)}
