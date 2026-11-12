"""refill_nano.py: sends again, one by one, the requests of a batch that OpenAI failed (HTTP 500), with the request
body of the batch's own input file, and adds the answers to the re-paired file. Usage: refill_nano.py <repaired.json>"""
import json, sys
from openai import OpenAI
f = sys.argv[1]; d = json.load(open(f)); c = OpenAI()
b = c.batches.retrieve(d["batch"])
inp = [json.loads(l) for l in c.files.content(b.input_file_id).text.split("\n") if l.strip()]
pre = 'Convert the following datetime to ISO-8601 format: "'
todo = [s for s, p in d["pairs"].items() if not p["answered"]]
by = {}
for x in inp:
    u = [m["content"] for m in x["body"]["messages"] if m["role"] == "user"][-1]
    by[u] = x["body"]
print(len(todo), "to send; body keys", sorted(inp[0]["body"].keys()), "model", inp[0]["body"]["model"])
n = 0; tok = [0, 0]
for r in json.load(open(sys.argv[2])):
    s = r["input"]
    if s in todo and not d["pairs"][s].get("refilled"):
        body = by.get(pre + r["input_payload"][1:-1] + '"') or by.get(pre + s + '"')
        if body is None: print("no body for", repr(s)); continue
        a = c.chat.completions.create(**body)
        d["pairs"][s].update(prediction=a.choices[0].message.content, refilled=True)
        tok[0] += a.usage.prompt_tokens; tok[1] += a.usage.completion_tokens; n += 1
d["refilled"] = n; d["refill_tokens"] = tok
json.dump(d, open(f, "w"), ensure_ascii=False)
print("refilled", n, "tokens in/out", tok, "still without answer", sum(1 for p in d["pairs"].values() if p["prediction"] is None))
