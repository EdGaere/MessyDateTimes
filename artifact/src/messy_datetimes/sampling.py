"""
sampling.py: the draws of `messy-datetimes sample` and their Horvitz-Thompson weights, as the paper drew and weighted
silver (Sections 3.1 and 4.4; the paper's make_samples_full.py, inclusion_full.py and score_families.py).

The draw. A stratum (the paper: a family) holds units (the paper: forms, the digit-masked patterns); up to 40 units of a
stratum are drawn by an Efraimidis-Spirakis draw on their records (a unit with uniform u and weight w has the key
u^(1/w); the largest keys are drawn), then up to 3 strings of each drawn unit by the same draw on the strings' records.
The uniforms are fixed per unit, never drawn from a generator: the BLAKE2b hash of the unit's key. The paper's draw
(the defaults: by family, seed 20261018) also keeps what the first release drew (the sampling state): a form the first
release saw keeps its replayed uniform, and a form it drew keeps the strings it drew. Any other seed hashes the seed
into every uniform and carries nothing over.

The weights. A unit's inclusion probability pi is estimated by repeating its stratum's draw 20,000 times (one
generator, seed 7, through the strata in sorted order). A scored string weighs its unit's records over pi, shared
equally by the unit's scored strings (records of sentinel strings left out); inside a cell (the paper: a family) the
strings' weights are normalised to the cell's share of its task's records, so a system's score on a task is the
weighted sum of its correct strings and the weights of a task sum to 1.

    cell = the family (by family); (stratum, task) otherwise: a family has one task, a language, property or zone
           stratum holds strings of both tasks, and each part is weighted to its own records
    task = the family's task as the tiers record it (the paper's for the families silver holds; else the share of NONE
           labels over the family's records), so a family never changes task between samples

Strings that leave the benchmark at scoring (excluded) are drawn like any other and carry no weight; they leave the
count of their unit's strings, as in the paper.
After the draw (the sampling state's after_draw; the paper's trim_canonical.py and inclusion_full.py). The canonical
filter was later applied to the string a system reads, so strings that are canonical once trimmed left the pool: a whole
form (the year alone) and some strings of another. The paper did not draw again. Its draw is replayed on the records the
forms had when it ran, the rows of a form that left since are dropped and their row ids stay unused, so the family holds
fewer than 40 forms. The inclusion probabilities of the other families stand as simulated then; the family that changed
is simulated again on its present records, for the number of forms it keeps, from its own random stream (seed 7 and
the CRC-32 of its name).
"""
import hashlib
import json
import re
import zlib
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from messy_datetimes.rules import CLEAN_ISO_FAMILY

FORMS, PER_FORM, SEED = 40, 3, 20261018            # make_family_sample.py / make_samples_full.py
SIMS, PI_SEED = 20000, 7                           # inclusion.py / inclusion_full.py
TASK_NAME = {"date": "parsing", "abstain": "abstention"}
ZONE = re.compile(r"(Z|[+-]\d{2}:\d{2})$")


def hash_u(*key) -> float:
    """a fixed uniform in (0, 1) for a unit: blake2b-64 of its key (make_samples_full.py)"""
    h = hashlib.blake2b(json.dumps(key, ensure_ascii=False).encode(), digest_size=8).digest()
    return (int.from_bytes(h, "big") + 0.5) / 2 ** 64


def es_top(u: np.ndarray, w: np.ndarray, k: int) -> np.ndarray:
    """indices of the k largest keys u^(1/w), compared as log key = ln(u) / w"""
    return np.argsort(-(np.log(u) / w), kind="stable")[:k]


def inclusion_probabilities(strata: Sequence[np.ndarray], k: int = FORMS, sims: int = SIMS,
                            seed=PI_SEED) -> List[np.ndarray]:
    """
    :param strata: the weights of each stratum's units, in the order the generator passes through them
    :param k: units drawn per stratum
    :return: per stratum, each unit's probability of being among the k drawn (1 when the stratum has at most k),
        estimated from sims repetitions of the draw, as inclusion_full.py (see floor_unseen)
    """
    rng = np.random.default_rng(seed)
    out = []
    for w in strata:
        w = np.asarray(w, dtype=float)
        if len(w) <= k:
            out.append(np.ones(len(w)))
            continue
        hits = np.zeros(len(w))
        for _ in range(sims // 100):                       # 100 draws at a time
            keys = rng.random((100, len(w))) ** (1.0 / w)
            top = np.argpartition(-keys, k - 1, axis=1)[:, :k]
            np.add.at(hits, top.ravel(), 1)
        out.append(hits / sims)
    return out


def after_draw(state: dict) -> Tuple[Dict[int, dict], Dict[int, float], Dict[str, int]]:
    """
    :param state: the sampling state
    :return: what changed in the frame after the paper's draw: the forms that left ({pattern_id: {"family", "records",
        "u", "rows"}}: its records, its replayed uniform (None: hashed) and its rows of the sample when drawn), the
        records other forms had when drawn, and the forms each changed family keeps of those drawn
    """
    a = state.get("after_draw") or {}
    return ({int(k): v for k, v in a.get("forms_gone", {}).items()},
            {int(k): v for k, v in a.get("records_at_draw", {}).items()}, dict(a.get("forms_drawn", {})))


def strata_at_draw(frame: "Frame") -> Dict[str, Tuple[List[int], np.ndarray]]:
    """
    :return: {family: (its forms by pattern_id, their records)} as the paper's draw met them: the forms that left since
        included, every form with the records it had then; families in sorted order
    """
    gone, at_draw, _ = after_draw(frame.state)
    out = {}
    for family, ids in frame.sampled_forms().items():
        ids = sorted(ids + [sk for sk, g in gone.items() if g["family"] == family])
        out[family] = (ids, np.array([gone[sk]["records"] if sk in gone else at_draw.get(sk, frame.forms[sk]["records"])
                                      for sk in ids], dtype=float))
    return out


def paper_inclusion(frame: "Frame", sims: int = SIMS, seed: int = PI_SEED) -> Dict[int, float]:
    """
    :return: {pattern_id: pi} of the paper's draw (FORMS per family) for the forms of the frame: simulated on the
        records at the draw (one stream through the families), then, for a family that changed after the draw, again
        on its present records, for the forms it keeps, from its own stream (inclusion_full.py)
    """
    _, _, kept = after_draw(frame.state)
    strata = strata_at_draw(frame)
    pis = inclusion_probabilities([w for _, w in strata.values()], sims=sims, seed=seed)
    pi = {sk: float(p) for (ids, _), ps in zip(strata.values(), pis) for sk, p in zip(ids, ps)}
    now = frame.sampled_forms()
    for family, k in kept.items():
        ids = now[family]
        w = np.array([frame.forms[sk]["records"] for sk in ids], dtype=float)
        ps = inclusion_probabilities([w], k=k, sims=sims, seed=[seed, zlib.crc32(family.encode())])[0]
        pi.update({sk: float(p) for sk, p in zip(ids, ps)})
    return {sk: p for sk, p in pi.items() if sk in frame.forms and frame.forms[sk]["records"] > 0}


def released_inclusion(frame: "Frame") -> Dict[int, float]:
    """
    :return: {pattern_id: pi} of the drawn forms, the probabilities silver's weights use (data/sampling_pi.json): the
        draw repeated 2,000,000 times per family, seed 20261113 and the CRC-32 of the family's name, until every drawn
        form has 30 hits (e7_inclusion.py, 2026-11-13). Simulating them again takes hours; they are shipped so that the
        defaults redraw silver's weights, and paper_inclusion (20,000 repetitions) is the procedure before that day.
    """
    from importlib import resources
    pi = json.loads(resources.files("messy_datetimes").joinpath("data/sampling_pi.json").read_text())
    return {int(sk): p for sk, p in pi.items() if int(sk) in frame.forms and frame.forms[int(sk)]["records"] > 0}


def floor_unseen(pi: Dict, drawn_units, sims: int = SIMS) -> int:
    """
    A drawn unit the simulation never drew (a draw rarer than 1 in sims) gets pi = 1 / (sims + 1): the draw itself
    counted as one more repetition. The paper's draw has none.

    :return: the number of units floored
    """
    n = 0
    for u in set(drawn_units):
        if pi[u] == 0:
            pi[u] = 1.0 / (sims + 1)
            n += 1
    return n


def zone_of(label: Optional[str]) -> str:
    """the zone stratum of a label: its UTC offset (+00:00 for Z), naive, NONE, or unlabelled"""
    if label is None:
        return "unlabelled"
    if label == "NONE":
        return "NONE"
    m = ZONE.search(label)
    return ("+00:00" if m.group(1) == "Z" else m.group(1)) if m else "naive"


class Frame:
    """
    The sampling frame: the strings of the pool outside the dm_ambiguous filter, by form, and the forms table.

    A string is a tuple (value, records, language, label, excluded, pattern_id), as the pool holds it: a value bronze
    merged across two forms is two strings again (the sampling state's split values), and the sentinel strings bronze
    leaves out are added (their tier rows are in the state). rows() reads the tier rows of drawn strings.
    """

    def __init__(self, forms: Sequence[dict], state: dict, bronze_rows):
        self.forms = {r["pattern_id"]: r for r in forms}
        self.state = state
        self.strings: Dict[int, list] = defaultdict(list)
        split = state["split_values"]
        for r in bronze_rows:
            if r["value"] in split:                        # one bronze row, two forms of the pool: as the pool has it
                for sk, n, lang in split[r["value"]]:
                    self.strings[sk].append((r["value"], n, lang, r["label"], r["excluded"], sk))
                continue
            self.strings[r["pattern_id"]].append((r["value"], r["records"], r["language"], r["label"], r["excluded"],
                                                  r["pattern_id"]))
        self.sentinel_rows = {r["value"]: r for r in state["sentinel_rows"]}
        for r in state["sentinel_rows"]:                   # sentinel strings: drawn like any other, never scored
            self.strings[r["pattern_id"]].append((r["value"], r["records"], r["language"], r["label"], r["excluded"],
                                                  r["pattern_id"]))
        self.control = defaultdict(list)                   # the control strings the paper's draw reads
        for v, sk, n, lang in state["control_rows"]:
            self.control[sk].append((v, n, lang, None, "clean_iso", sk))

    def rows(self, strings: Sequence[tuple], bronze_rows) -> List[dict]:
        """
        :param strings: drawn strings of this frame
        :param bronze_rows: the bronze tier, read again
        :return: their tier rows, in order: bronze's (with the form, records and language of the string, for a split
            value), the state's for a sentinel string
        """
        want = {s[0] for s in strings if s[0] not in self.sentinel_rows}
        found = {r["value"]: r for r in bronze_rows if r["value"] in want}
        out = []
        for s in strings:
            r = dict(self.sentinel_rows[s[0]] if s[0] in self.sentinel_rows else found[s[0]])
            r["pattern_id"], r["records"], r["language"] = s[5], s[1], s[2]
            out.append(r)
        return out

    def sampled_forms(self) -> Dict[str, List[int]]:
        """{family: its forms with records outside dm_ambiguous, by pattern_id}, families in sorted order"""
        by = defaultdict(list)
        for sk, f in self.forms.items():
            if f["records"] > 0:
                by[f["family"]].append(sk)
        return {fam: sorted(by[fam]) for fam in sorted(by)}


# ---- the draws ------------------------------------------------------------------------------------------------------
def draw_paper(frame: Frame, per_stratum: int = FORMS, per_form: int = PER_FORM) -> List[Tuple[str, int, tuple]]:
    """
    The paper's family sample (make_samples_full.py), the control stratum included when the frame holds its strings.

    :return: the drawn strings in sample order: (family, pattern_id, string). The paper's draw in full (per_stratum =
        FORMS) is replayed on the frame as it was drawn (strata_at_draw); a row of a form that left the pool since has
        the string None: it is not part of the sample and keeps its place in the order
    """
    form_u = {int(k): u for k, u in frame.state["form_u_replayed"].items()}
    wdc1 = {int(k): v for k, v in frame.state["wdc1_strings"].items()}
    gone = after_draw(frame.state)[0] if per_stratum == FORMS else {}
    strata = strata_at_draw(frame) if per_stratum == FORMS else {
        family: (ids, np.array([frame.forms[sk]["records"] for sk in ids], dtype=float))
        for family, ids in frame.sampled_forms().items()}
    out = []
    for family, (ids, w) in strata.items():
        if family == CLEAN_ISO_FAMILY and not frame.control:
            continue                                       # the control strings are shipped for the paper's draw
        u = np.array([form_u.get(sk, None) or gone.get(sk, {}).get("u") or hash_u("form", sk) for sk in ids])
        source = frame.control if family == CLEAN_ISO_FAMILY else frame.strings
        for j in es_top(u, w, per_stratum):
            sk = ids[j]
            if sk in gone:                                 # drawn, and out of the pool since: its rows stay unused
                out.extend((family, sk, None) for _ in range(gone[sk]["rows"]))
                continue
            strings = source.get(sk, [])
            if sk in wdc1 and sk < 1_000_001:              # drawn by wdc.1 too: its strings stand
                by_value = {s[0]: s for s in strings}
                picks = [by_value[v] for v in wdc1[sk] if v in by_value]
                assert len(picks) == len(wdc1[sk]), f"form {sk}: a wdc.1 string is missing from the frame"
            else:
                assert strings, f"form {sk} of {family}: no strings in the frame"
                us = np.array([hash_u("string", s[0]) for s in strings])
                picks = [strings[i] for i in es_top(us, np.array([s[1] for s in strings], dtype=float), per_form)]
            out.extend((family, sk, s) for s in picks)
    return out


def units_by_stratum(frame: Frame, by: str) -> Dict[str, Dict[tuple, list]]:
    """
    :param by: family, language, property or zone
    :return: {stratum: {unit key: [(string, weight)]}} over the frame's families (the control stratum left out); a unit
        is a form inside its stratum, and a string's weight its records (by property: its records times its form's
        share of that property)
    """
    out = defaultdict(lambda: defaultdict(list))
    for sk, strings in frame.strings.items():
        f = frame.forms.get(sk)
        if f is None or f["family"] == CLEAN_ISO_FAMILY or f["records"] <= 0:
            continue
        if by == "property":
            props = f.get("by_property") or {"(unknown)": 1}
            total = float(sum(props.values()))
            for p, n in props.items():
                share = n / total
                for s in strings:
                    out[p][(p, sk)].append((s, s[1] * share))
            continue
        for s in strings:
            stratum = f["family"] if by == "family" else (s[2] or "(none)") if by == "language" else zone_of(s[3])
            out[stratum][(stratum, sk)].append((s, s[1]))
    return {k: dict(v) for k, v in sorted(out.items())}


def draw_strata(strata: Dict[str, Dict[tuple, list]], seed: int, per_stratum: int = FORMS,
                per_form: int = PER_FORM) -> List[Tuple[str, tuple, tuple, float]]:
    """
    A fresh draw: every uniform is the hash of (seed, unit), nothing carried over.

    :return: the drawn strings: (stratum, unit key, string, its weight in the unit)
    """
    out = []
    for stratum, units in strata.items():
        keys = sorted(units, key=lambda k: (k[1], str(k[0])))
        w = np.array([sum(x for _, x in units[k]) for k in keys], dtype=float)
        u = np.array([hash_u("seed", seed, "unit", k[0], k[1]) for k in keys])
        for j in es_top(u, w, per_stratum):
            key = keys[j]
            members = units[key]
            us = np.array([hash_u("seed", seed, "string", s[0]) for s, _ in members])
            ws = np.array([x for _, x in members], dtype=float)
            out.extend((stratum, key, members[i][0], members[i][1]) for i in es_top(us, ws, per_form))
    return out


# ---- the weights ----------------------------------------------------------------------------------------------------
def scored(excluded: Optional[str]) -> bool:
    """a drawn string the scorer keeps (a control string is kept, and then weighs nothing)"""
    return excluded in (None, "clean_iso")


def ht_weights(rows: Sequence[dict], unit_occ: Dict, unit_pi: Dict, cell_occ: Dict, cell_task: Dict) -> List[Optional[float]]:
    """
    :param rows: the drawn strings in sample order, each {"unit", "cell", "excluded"}
    :param unit_occ: a unit's records, sentinel records left out (the pi stays as drawn)
    :param unit_pi: a unit's inclusion probability
    :param cell_occ: a cell's records in the population, sentinel records left out
    :param cell_task: a cell's task (parsing, abstention), None for the control stratum
    :return: each row's score weight (None for a row that is not scored): its cell's share of its task's records times
        its own share of the cell (score_families.py --dump-rows)
    """
    per_unit = defaultdict(int)
    for r in rows:
        if scored(r["excluded"]):
            per_unit[r["unit"]] += 1
    sw = {i: unit_occ[r["unit"]] / unit_pi[r["unit"]] / per_unit[r["unit"]] for i, r in enumerate(rows) if scored(r["excluded"])}
    cell_sw = defaultdict(float)
    for i in sw:
        cell_sw[rows[i]["cell"]] += sw[i]
    task_occ = defaultdict(float)
    for c in cell_sw:
        if cell_task[c] is not None:
            task_occ[cell_task[c]] += cell_occ[c]
    out = []
    for i, r in enumerate(rows):
        c = r["cell"]
        if i not in sw or cell_task[c] is None or r["excluded"] is not None:
            out.append(None)
        else:
            out.append(float(cell_occ[c] / task_occ[cell_task[c]] * sw[i] / cell_sw[c]))
    return out


def paper_tasks(rows: Sequence[dict], unit_occ: Dict, unit_pi: Dict) -> Dict[str, str]:
    """the paper's own task rule on a family sample: abstention when the weighted share of NONE labels exceeds 1/2"""
    per_unit = defaultdict(int)
    for r in rows:
        if scored(r["excluded"]):
            per_unit[r["unit"]] += 1
    num, den = defaultdict(float), defaultdict(float)
    for r in rows:
        if scored(r["excluded"]):
            s = unit_occ[r["unit"]] / unit_pi[r["unit"]] / per_unit[r["unit"]]
            num[r["cell"]] += s * (r["label"] == "NONE")
            den[r["cell"]] += s
    return {c: TASK_NAME["abstain" if num[c] / den[c] > 0.5 else "date"] for c in den}
