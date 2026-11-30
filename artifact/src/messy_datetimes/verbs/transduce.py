"""
transduce: a language model answers k values in one prompt (transduction, the the batching experiment method), for each column of the
column tier and each k, and for each in-prompt batch of the batching experiment (composition X).

    messy-datetimes transduce --tier columns_seed20261101.jsonl.gz --system vllm:microsoft/Phi-4-mini-instruct \\
        --base-url http://127.0.0.1:9010/v1 --revision cfbefacb99257ffa30c83adab238a50856ac3083 --host local
    messy-datetimes transduce --tier columns_seed20261101.jsonl.gz --system qwen3-4b --reasoning off \\
        --base-url http://127.0.0.1:9011/v1 --host local --plan "*:100,*:10,*:1000,*:1,X:100,X:10,X:1000,X:1"

The prompt is the batched prompt verbatim (the k values numbered, one per line, `run --values-per-prompt`); the reply's
lines are aligned by number as the batching experiment's (runners.llm.align): a value whose line is lost gets an answer no reference
holds, wrong on both tasks. A step of --plan is <cell>:<k> as in `generate` (* for every cell not named before at that
k, X for the the batching experiment batches); a column enters a step when it has at least k prompt strings, and its k values are its
first k prompt strings. The output cap is 40 tokens per value + 50, at most 32,000 (as `run --values-per-prompt`; for
Claude Haiku 5.5, whose reasoning counts against it, the paper's 3,000 to 64,000 by k, registry batched_max_tokens), and
on a vLLM server at most the context the prompt leaves; a call cut at the cap keeps the lines it wrote.

Output, under --out/<system>: answers.jsonl, one line per value {"system", "composition", "column_id" (the item for
X), "k", "id", "answer"}, which `score --tier <the column tier> --on prompt` reads; calls.jsonl, one line per (item,
k): model, revision, host, prompt id, seed, k, composition, item, date, concurrency, request settings, wall clock,
tokens, stop reason, alignment errors and the reply. A run that stops resumes where it stopped; a call whose request
failed moves to errors.jsonl and runs again.
"""
import json
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from messy_datetimes.verbs.generate import X_SEED, log, slug

EPILOG = __doc__.split("\n\n", 1)[1]
PAPER_PLAN = "m1:100,m1-min1100:100,m2-same:100,m2-any:100,m10-any:100,*:100,*:10,*:1000,*:1"


def add_arguments(p):
    from messy_datetimes.tiers import add_data_argument
    p.add_argument("--tier", required=True, help="the column tier (from `columns`)")
    p.add_argument("--system", required=True, help="a registry model or <backend>:<model> (vllm, openai, anthropic)")
    p.add_argument("--model-name", help="the model name to send (vLLM: the name the server serves)")
    p.add_argument("--base-url", help="the endpoint (vLLM: http://127.0.0.1:8000/v1)")
    p.add_argument("--api-key-env", help="the variable holding an OpenAI-compatible endpoint's key")
    p.add_argument("--reasoning", choices=["on", "off"],
                   help="a registry model's reasoning switch (Qwen3, Claude Haiku 5.5; default: the model's own)")
    p.add_argument("--revision", default="", help="the model's revision, recorded (e.g. the Hugging Face commit)")
    p.add_argument("--host", default="", help="where the model ran, recorded: TPU, local, API, hosted")
    p.add_argument("--plan", default=PAPER_PLAN,
                   help="the steps, <cell>:<k> comma-separated (default the column cells in generate's order; add "
                        "X:<k> for the the batching experiment batches)")
    p.add_argument("--max-tokens-by-k", default="",
                   help="the output cap per k, k:tokens comma-separated (e.g. the batching experiment's Claude run: "
                        "1:3000,10:4000,100:8000,1000:64000); a k not named keeps 40 tokens per value + 50, at most "
                        "32,000")
    p.add_argument("--concurrency", type=int, default=32, help="requests in flight (default 32)")
    p.add_argument("--timeout", type=float, default=3600.0, help="seconds a request may take (default 3600)")
    p.add_argument("--limit", type=int, help="stop after this many new calls (a smoke test)")
    p.add_argument("--out", default="transduction", help="the output directory (default transduction)")
    add_data_argument(p)


def read_columns(path):
    """{column_id: {"cell", "seed", "prompt": [(id, input)] in order}} from the column tier"""
    from messy_datetimes.tiers import read_jsonl
    cols = {}
    for r in read_jsonl(Path(path)):
        c = cols.setdefault(r["column_id"], {"cell": r["cell"], "seed": r["seed"], "prompt": {}})
        if r["role"] == "prompt":
            c["prompt"][r["position"]] = (r["id"], r["input"])
    for c in cols.values():
        c["prompt"] = [c["prompt"][i] for i in range(len(c["prompt"]))]
    return cols


def plan_calls(plan: str, cols: dict, x_rows=None):
    """the (composition, item, k, seed, [(id, input)]) of each step, in the plan's order, each (item, k) once"""
    cells = sorted({c["cell"] for c in cols.values()})
    named = defaultdict(set)
    steps = []
    for step in plan.split(","):
        cell, k = step.strip().rsplit(":", 1)
        steps.append((cell, int(k)))
        if cell not in ("*", "X"):
            named[int(k)].add(cell)
    seen = set()
    for cell, k in steps:
        if cell == "X":
            if x_rows is None:
                continue
            from messy_datetimes.runners.llm import batched_calls
            for n, call in enumerate(batched_calls(x_rows, k, X_SEED)):
                key = (f"X-k{k}-{n:05d}", k)
                if key not in seen:
                    seen.add(key)
                    yield "X", key[0], k, X_SEED, [(r["id"], r["input"]) for r in call]
            continue
        chosen = [c for c in cells if c not in named[k]] if cell == "*" else [cell]
        for cid in sorted(cols):
            c = cols[cid]
            if c["cell"] in chosen and len(c["prompt"]) >= k and (cid, k) not in seen:
                seen.add((cid, k))
                yield c["cell"], cid, k, c["seed"], c["prompt"][:k]


def main(a) -> int:
    from messy_datetimes.runners.llm import Client, ContextExceeded, align, batched_cap, render_batched, resolve, with_token_cap
    from messy_datetimes.tiers import read_tier
    spec = resolve(a.system, a.model_name, a.reasoning)
    client = Client(spec["backend"], a.base_url, a.api_key_env, timeout=a.timeout, fit_context=True)
    client.probe(spec["model"])
    out = Path(a.out) / slug(a.system if not a.model_name else f"{a.system}_{a.model_name}")
    out.mkdir(parents=True, exist_ok=True)
    calls_path, answers_path = out / "calls.jsonl", out / "answers.jsonl"
    done = set()
    if calls_path.exists():               # a request that failed is not a result: moved to errors.jsonl, run again
        kept, failed = [], []
        for line in open(calls_path, encoding="utf-8"):
            (failed if "error" in json.loads(line) else kept).append(line)
        if failed:
            with open(out / "errors.jsonl", "a", encoding="utf-8") as f:
                f.writelines(failed)
            tmp = calls_path.with_suffix(".jsonl.tmp")
            tmp.write_text("".join(kept), encoding="utf-8")
            tmp.replace(calls_path)
            log(f"{len(failed):,} failed requests moved to errors.jsonl, to run again")
        done = {(json.loads(l)["item"], json.loads(l)["k"]) for l in kept}
        if answers_path.exists():         # answers of a call that has no record (the run stopped between the two)
            lines = [l for l in open(answers_path, encoding="utf-8")
                     if (json.loads(l)["column_id"], json.loads(l)["k"]) in done]
            answers_path.write_text("".join(lines), encoding="utf-8")
    CAPS = {int(k): int(v) for k, v in (x.split(":") for x in a.max_tokens_by_k.split(",") if x)}
    cols = read_columns(a.tier)
    x_rows = list(read_tier("silver", a.data)) if "X:" in a.plan else None
    calls = [c for c in plan_calls(a.plan, cols, x_rows) if (c[1], c[2]) not in done]
    if a.limit:
        calls = calls[:a.limit]
    log(f"{len(done):,} calls done, {len(calls):,} to run ({spec['model']}, {a.concurrency} in flight)")
    lock, counter, t_start = threading.Lock(), Counter(), time.time()

    def one(call):
        composition, item, k, seed, values = call
        request = with_token_cap(spec["request"], CAPS.get(k) or batched_cap(spec["registry"], k, a.reasoning))
        system, user = render_batched([v for _, v in values])
        rec = {"item": item, "composition": composition, "k": k, "seed": seed, "system": a.system,
               "model": spec["model"], "revision": a.revision, "host": a.host, "prompt_id": "batched",
               "date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "concurrency": a.concurrency,
               "request": request}
        try:
            reply, info = client.chat(spec["model"], system, user, request)
        except ContextExceeded as e:              # the prompt alone fills the context: every line lost
            reply, info = None, {}
            rec["context_exceeded"] = str(e)
        except RuntimeError as e:
            rec["error"] = str(e)[:300]
            return rec, None
        answers, errors = align(reply, k)
        rec.update(wall_ms=info.get("ms"), tokens_in=info.get("tokens_in"), tokens_out=info.get("tokens_out"),
                   stop=info.get("stop"), alignment_errors=errors, raw=reply,
                   **{f: info[f] for f in ("prompt_tokens", "context", "max_tokens_sent") if f in info})
        return rec, [{"system": a.system, "composition": composition, "column_id": item, "k": k, "id": i,
                      "answer": ans} for (i, _), ans in zip(values, answers)]

    def finish(rec, answers):
        with lock:
            if answers is not None:
                with open(answers_path, "a", encoding="utf-8") as f:
                    f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in answers)
            with open(calls_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            counter["done"] += 1
            counter["error"] += "error" in rec
            counter["lost"] += sum((rec.get("alignment_errors") or {}).values())
            if counter["done"] % 100 == 0 or counter["done"] == len(calls):
                log(f"{counter['done']:,}/{len(calls):,} ({time.time() - t_start:.0f} s): request errors "
                    f"{counter['error']:,}, alignment errors {counter['lost']:,}; last {rec['composition']} k={rec['k']}")

    def guarded(call):
        try:
            return one(call)
        except Exception as e:                    # a failure of the harness, not of the model: recorded, run goes on
            return {"item": call[1], "composition": call[0], "k": call[2], "error": f"{type(e).__name__}: {e}"[:300]}, None

    with ThreadPoolExecutor(a.concurrency) as ex:
        for fut in as_completed([ex.submit(guarded, c) for c in calls]):
            finish(*fut.result())
    return 0 if not counter["error"] else 1
