"""
cascade: a rule-based parser followed by a language model, composed from the answers both gave alone (the cascade sections ('Cascades'; 'A rule-based parser followed by a language model')).

A cascade answers with the first stage's answer when it gives one and with the second stage's otherwise. A parser's
"no answer" covers its loud failures and its correct abstentions, which it cannot tell apart, so both are routed. No
system is run: the verb reads two systems' answers (files of `run`, or the paper's own), composes the cascade per
tier row, scores it as `score` does, and reports

    routed      share of the records sent to the second stage (both tasks, each at its share of the pool's records)
    residual    share the first stage answers wrongly, which the cascade keeps
    oracle      the score over both tasks when exactly the values the first stage gets wrong are routed; it uses the
                labels: a bound, not a system
    ms          mean latency per value, composed: the first stage's mean + routed x the second stage's mean. When the
                second stage's answers hold a latency per row (`run` writes "ms"), its mean over the routed rows is
                used and printed beside its mean over all rows; --first-ms and --second-ms give the means otherwise.
                With --answers paper, the paper's own (data/paper_timing.json), and
    $/M         the cost per million values, as the paper's cascade table: the second stage's API price or GPU rent

    messy-datetimes cascade --tier silver --answers paper                         the twelve cascades of the paper
    messy-datetimes cascade --tier silver --answers paper --first dateparser-strict \\
        --second anthropic-claude-5.5-haiku__direct1_full --bare-time-filter       with the bare-time pre-filter (5.4)
    messy-datetimes cascade --tier silver --answers paper --first dateparser-strict \\
        --second anthropic-claude-5.5-haiku__direct1_full --boot 2000 --out answers_cascade.jsonl
    messy-datetimes cascade --tier silver --answers a_parser.jsonl --answers a_model.jsonl --first dateparser-strict \\
        --second qwen3-4b

--bare-time-filter adds, for every pair, the cascade with a pre-filter between the stages: a value the first stage
leaves unanswered is answered NONE without a model call when it holds a time of day and no other digit
(rules.bare_time); the rest is routed as before. Its name is cascade__<first>__bare_time__<second>; its routed share
and composed latency count only the values still routed.

--out writes the cascade's answers in the layout of `run`, so `score` reads them. A first stage that answers in the
machine's local time (the JavaScript parsers and Natty) is refused: its zone cannot be re-attached to the composed
answers, which mix it with the second stage's.
"""
import io
import json
import sys
from pathlib import Path

from messy_datetimes.rules import bare_time
from messy_datetimes.tiers import add_data_argument, read_jsonl, read_tier
from messy_datetimes.verbs import score as S

EPILOG = __doc__.split("\n\n", 1)[1]
PAPER_FIRST = ["dateparser-strict", "dateparser-null", "dateutil-fuzzy"]
PAPER_SECOND = ["anthropic-claude-5.5-haiku__direct1_full", "anthropic-claude-5.5-haiku__direct1_conv_full",
                "vllm-qwen3_4b_it_greedy_nothink__direct2", "vllm-qwen3_4b_it_greedy_nothink__direct1_conv"]


def add_arguments(p):
    p.add_argument("--tier", required=True, help="gold, silver, bronze, or a file in the tiers' layout")
    p.add_argument("--answers", required=True, action="append",
                   help="an answers file holding the stages' answers (repeatable), or 'paper' for the paper's own")
    p.add_argument("--first", action="append", help="first stage: a system of the answers (repeatable; with --answers paper, default: the paper's three)")
    p.add_argument("--second", action="append", help="second stage: a system of the answers (repeatable; with --answers paper, default: the paper's four)")
    p.add_argument("--boot", type=int, default=0, help="bootstrap replicates for the intervals (the paper: 2000)")
    p.add_argument("--first-ms", type=float, help="the first stage's mean latency per value, ms (one --first)")
    p.add_argument("--second-ms", type=float, help="the second stage's mean latency per value, ms (one --second)")
    p.add_argument("--bare-time-filter", action="store_true",
                   help="also compose each cascade with the bare-time pre-filter between the stages (the cascade sections ('Cascades'; 'A rule-based parser followed by a language model'))")
    p.add_argument("--out", help="write the cascades' answers to this file, in the layout of run")
    p.add_argument("--json", help="write every number to this JSON file")
    add_data_argument(p)


def name(first: str, second: str, filtered: bool = False) -> str:
    return f"cascade__{first}__bare_time__{second}" if filtered else f"cascade__{first}__{second}"


def compose(first: dict, second: dict, filtered: frozenset = frozenset()) -> dict:
    """the cascade's answers {id: answer}: the first stage's when it is not None, else NONE for an id the pre-filter
    catches (filtered: ids whose string is a bare time), else the second stage's"""
    return {i: a if a is not None else "NONE" if i in filtered else second.get(i) for i, a in first.items()}


def latencies(sources) -> dict:
    """{system: {id: ms}} of the answers files that hold a latency per row (the paper's release files hold none)"""
    out = {}
    for src in sources:
        if src in S.PAPER_ANSWERS or not Path(src).exists():
            continue
        side = Path(src + ".meta.json")
        default = json.loads(side.read_text()).get("system") if side.exists() else None
        for r in read_jsonl(Path(src)):
            if r.get("ms") is not None and "id" in r:
                out.setdefault(r.get("system") or default or Path(src).name, {})[r["id"]] = r["ms"]
    return out


def cascades(rows, systems, firsts, seconds, boot=0, ms=None, first_ms=None, second_ms=None, bare_time_filter=False) -> dict:
    """
    :param rows: the tier's rows
    :param systems: score.load_answers() of the stages
    :param ms: latencies()
    :return: {"score": score()'s result over the stages, the cascades and the oracles,
              "cascades": {name: {first, second, routed, routed_abstention, residual, second_on_routed, oracle,
                                  [ms, ms_second_all, ms_second_routed]}}}
    """
    ms = ms or {}
    for f in firsts:
        if systems[f]["meta"].get("local_zone"):
            raise SystemExit(f"{f} answers in the machine's local time ({systems[f]['meta']['local_zone']}): not a first stage here")
    stages = {s: systems[s] for s in dict.fromkeys(firsts + seconds)}
    dump = io.StringIO()
    S.score(rows, stages, dump=dump)                           # the stages' verdicts per row, and the rows' weights
    ok, w = {}, {}
    share = S.task_share()
    for line in dump.getvalue().splitlines():
        r = json.loads(line)
        ok.setdefault(r["system"], {})[r["id"]] = r["correct"]
        w[r["id"]] = (share[r["task"]] * r["weight"], r["task"])
    tot = sum(x for x, _ in w.values())                        # 1 when the tier holds both tasks
    everything = dict(stages)
    info = {}
    caught = frozenset(r["id"] for r in rows if bare_time(r["input"])) if bare_time_filter else frozenset()
    for f in firsts:
        fa = systems[f]["answers"]
        for s, filtered in [(s, x) for s in seconds for x in ((False, True) if bare_time_filter else (False,))]:
            sa = systems[s]["answers"]
            n = name(f, s, filtered)
            pre = caught if filtered else frozenset()
            errors = {i: e for i, e in (systems[s].get("errors") or {}).items() if fa.get(i) is None and i not in pre}
            everything[n] = {"answers": compose(fa, sa, pre), "meta": {}, "errors": errors}
            if not filtered:
                everything["oracle__" + n[9:]] = {"answers": {i: sa.get(i) if not ok[f].get(i, True) else a for i, a in fa.items()},
                                                  "meta": {}, "errors": {}}
            routed = [i for i in w if fa.get(i) is None and i not in pre]
            kept_wrong = [i for i in w if fa.get(i) is not None and not ok[f][i]]
            r = sum(w[i][0] for i in routed) / tot
            c = {"first": f, "second": s, "bare_time_filter": filtered, "routed": r, "routed_rows": len(routed),
                 "filtered": sum(w[i][0] for i in w if fa.get(i) is None and i in pre) / tot,
                 "routed_abstention": sum(w[i][0] for i in routed if w[i][1] == "abstention") / tot,
                 "residual": sum(w[i][0] for i in kept_wrong) / tot,
                 "second_on_routed": sum(w[i][0] * ok[s][i] for i in routed) / (r * tot) if r else None}
            m1 = first_ms if first_ms is not None else _mean(ms.get(f), w)
            m2 = second_ms if second_ms is not None else _mean(ms.get(s), w)
            m2r = _mean(ms.get(s), w, routed) if second_ms is None else None
            if m1 is not None and m2 is not None:
                c.update({"ms_first": m1, "ms_second_all": m2, "ms_second_routed": m2r,
                          "ms": m1 + r * (m2r if m2r is not None else m2)})
            info[n] = c
    result = S.score(rows, everything, boot)
    for n, c in info.items():
        c["oracle"] = None if c["bare_time_filter"] else result.get("both", {}).get("oracle__" + n[9:], {}).get("weighted")
    return {"score": result, "cascades": info}


def _mean(ms, w, ids=None):
    """the record-weighted mean latency of a system over the scored rows (or over ids), None without latencies"""
    if not ms:
        return None
    ids = [i for i in (w if ids is None else ids) if i in ms]
    tot = sum(w[i][0] for i in ids)
    return sum(w[i][0] * ms[i] for i in ids) / tot if tot else None


def add_paper_costs(out: dict):
    """the paper's composed latency and cost per million values, for the paper's own answers: the first stage's mean +
    the routed share x the second stage's mean x the ratio of its latency on routed strings (timing check of 200
    strings); an API model at its tokens per call and list price, a local model at its time and the GPU's hourly rent"""
    t = S.paper_timing()
    ms, seconds, ratio = t["ms"], t["cascade"]["second"], t["cascade"]["ratio"]
    alone = out["alone"] = {}
    for s in out["score"]["systems"]:
        if s in seconds:
            alone[s] = {"ms": seconds[s]["ms"], "usd_per_million": seconds[s]["usd_per_million"]}
        elif s in ms and not s.startswith(("cascade__", "oracle__")):
            alone[s] = {"ms": ms[s]}
    for c in out["cascades"].values():
        key = f"{c['first']}|{c['second']}"
        if "ms" in c or key not in ratio:
            continue
        x, r = seconds[c["second"]], ratio[key]
        c["ms"] = ms[c["first"]] + c["routed"] * x["ms"] * r
        c["usd_per_million"] = c["routed"] * x["usd_per_million"] * (r if x["paid_by"] == "hour" else 1.0)


def report(out: dict, file=sys.stdout):
    r = out["score"]
    pct = lambda x: "     " if x is None else f"{100 * x:5.1f}"
    width = max(len(n) for n in list(out["cascades"]) + r["systems"] if not n.startswith("oracle__"))
    print(f"{r['rows_scored']} rows scored. Accuracy and shares in % of records.", file=file)
    print(f"{'system':{width}s} {'pars.':>5s} {'abst.':>5s} {'both':>5s} {'95% CI':>13s} {'routed':>6s} {'resid.':>6s} {'oracle':>6s} {'ms':>8s} {'$/M':>6s}", file=file)
    for n in r["systems"]:
        if n.startswith("oracle__"):
            continue
        t = r["tasks"]
        b = r.get("both", {}).get(n, {})
        ci = b.get("weighted_ci")
        c = out["cascades"].get(n, {})
        x = c or out.get("alone", {}).get(n, {})
        print(f"{n:{width}s} {pct(t.get('parsing', {}).get(n, {}).get('weighted'))} {pct(t.get('abstention', {}).get(n, {}).get('weighted'))} "
              f"{pct(b.get('weighted'))} " + (f"[{100 * ci[0]:5.1f},{100 * ci[1]:5.1f}]" if ci else " " * 13)
              + (f" {pct(c['routed']):>6s} {pct(c['residual']):>6s} {pct(c['oracle']):>6s}" if c else " " * 21)
              + (f" {x['ms']:8.1f}" if x.get("ms") is not None else "")
              + (f" {x['usd_per_million']:6.2f}" if x.get("usd_per_million") is not None else ""), file=file)
    for n, c in out["cascades"].items():
        if c.get("ms_second_routed") is not None:
            print(f"{n}: the second stage takes {c['ms_second_routed']:.1f} ms on the routed values, {c['ms_second_all']:.1f} ms on all",
                  file=file)


def main(a) -> int:
    rows = list(read_tier(a.tier, a.data))
    systems = S.load_answers(a.answers, a.data)
    paper = "paper" in a.answers
    firsts = a.first or (PAPER_FIRST if paper else None)
    seconds = a.second or (PAPER_SECOND if paper else None)
    if not firsts or not seconds:
        raise SystemExit("name the stages: --first <system> --second <system> (the answers hold "
                         f"{len(systems)} systems, e.g. {sorted(systems)[:5]})")
    unknown = [s for s in firsts + seconds if s not in systems]
    if unknown:
        raise SystemExit(f"no answers for {unknown}; the answers hold {len(systems)} systems, e.g. {sorted(systems)[:5]}")
    if (a.first_ms is not None and len(firsts) > 1) or (a.second_ms is not None and len(seconds) > 1):
        raise SystemExit("--first-ms and --second-ms belong to one --first and one --second")
    out = cascades(rows, systems, firsts, seconds, a.boot, latencies(a.answers), a.first_ms, a.second_ms, a.bare_time_filter)
    if a.answers == ["paper"] and a.tier == "silver" and a.first_ms is None and a.second_ms is None:
        add_paper_costs(out)
    report(out)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            for n in out["cascades"]:
                c = out["cascades"][n]
                pre = frozenset(r["id"] for r in rows if bare_time(r["input"])) if c["bare_time_filter"] else frozenset()
                both = compose(systems[c["first"]]["answers"], systems[c["second"]]["answers"], pre)
                for r in rows:
                    if r["id"] in both:
                        f.write(json.dumps({"id": r["id"], "system": n, "answer": both[r["id"]]}, ensure_ascii=False) + "\n")
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0
