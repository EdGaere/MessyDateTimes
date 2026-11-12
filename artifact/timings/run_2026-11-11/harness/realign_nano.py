"""realign_nano.py: re-pairs the answers of an OpenAI batch with their inputs by custom_id (read-only API calls: the
batch object, its input file, its output file and its error file). Usage: realign_nano.py <batch_id> <all_results.batch.json> <out.json>"""
import json, os, sys
from openai import OpenAI
bid, allres, out = sys.argv[1:4]
c = OpenAI()
b = c.batches.retrieve(bid)
print("status", b.status, "counts", b.request_counts, "error_file", bool(b.error_file_id), "expires/completed", b.expires_at, b.completed_at)
inp = [json.loads(l) for l in c.files.content(b.input_file_id).text.split("\n") if l.strip()]
outp = [json.loads(l) for l in c.files.content(b.output_file_id).text.split("\n") if l.strip()]
err = [json.loads(l) for l in c.files.content(b.error_file_id).text.split("\n") if l.strip()] if b.error_file_id else []
print(len(inp), "requests", len(outp), "answers", len(err), "errors")
def user(x): return [m["content"] for m in x["body"]["messages"] if m["role"] == "user"][-1]
cont = {x["custom_id"]: user(x) for x in inp}
vals = list(cont.values())
pre = os.path.commonprefix(vals); suf = os.path.commonprefix([v[::-1] for v in vals])[::-1]
print("prefix", repr(pre), "suffix", repr(suf))
rows = json.load(open(allres))
key = {}
for r in rows:
    key[r["input"]] = r["input"]; key[r["input_payload"]] = r["input"]; key[r["input_payload"][1:-1]] = r["input"]
ans = {}
for x in outp:
    ch = x["response"]["body"]["choices"] if x["response"]["status_code"] == 200 else None
    ans[x["custom_id"]] = ch[0]["message"]["content"] if ch else None
pairs, unmatched = {}, 0
for cid, v in cont.items():
    core = v[len(pre):len(v) - len(suf)] if suf else v[len(pre):]
    s = key.get(core)
    if s is None: unmatched += 1; continue
    pairs[s] = {"answered": cid in ans, "prediction": ans.get(cid)}
print("unmatched requests", unmatched, "inputs paired", len(pairs), "of", len({r['input'] for r in rows}), "answered", sum(p["answered"] for p in pairs.values()))
codes = {}
for e in err:
    k = str((e.get("response") or {}).get("status_code")) + " " + str(((e.get("error") or {}) or {}).get("code") or (((e.get("response") or {}).get("body") or {}).get("error") or {}).get("code"))
    codes[k] = codes.get(k, 0) + 1
print("error codes", codes)
same = sum(1 for r in rows if pairs.get(r["input"], {}).get("prediction") == r["prediction"])
print("rows whose stored prediction equals the re-paired one", same, "of", len(rows))
json.dump({"batch": bid, "status": b.status, "requests": len(inp), "answers": len(outp), "errors": len(err), "error_codes": codes, "pairs": pairs}, open(out, "w"), ensure_ascii=False)
