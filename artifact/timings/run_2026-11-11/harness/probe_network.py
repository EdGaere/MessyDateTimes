"""probe_network.py: Step 4 (2026-11-11), the network's share of an API call from the timing host: 20 requests without
an API key to each vendor (answered 401 before any model runs), timed end to end, each on a fresh connection and again
on a kept connection. Writes out/network_probe.json (medians in ms).
    python probe_network.py <out dir>
"""
import json, statistics, sys, time, datetime
from os import path
import requests
URLS = {"anthropic": "https://api.anthropic.com/v1/messages", "openai": "https://api.openai.com/v1/chat/completions"}
BODY = {"model": "x", "max_tokens": 1, "messages": [{"role": "user", "content": "x"}]}
out = {"n": 20, "utc": datetime.datetime.utcnow().isoformat(timespec="seconds")}
for vendor, url in URLS.items():
    fresh, kept, codes = [], [], set()
    for _ in range(20):
        t = time.perf_counter(); r = requests.post(url, json=BODY, timeout=30); fresh.append(1000 * (time.perf_counter() - t)); codes.add(r.status_code)
    with requests.Session() as s:
        s.post(url, json=BODY, timeout=30)
        for _ in range(20):
            t = time.perf_counter(); r = s.post(url, json=BODY, timeout=30); kept.append(1000 * (time.perf_counter() - t)); codes.add(r.status_code)
    out[vendor] = {"status": sorted(codes), "fresh_ms_median": statistics.median(fresh), "kept_ms_median": statistics.median(kept),
                   "fresh_ms": fresh, "kept_ms": kept}
    print(vendor, sorted(codes), round(out[vendor]["fresh_ms_median"]), round(out[vendor]["kept_ms_median"]))
json.dump(out, open(path.join(sys.argv[1], "network_probe.json"), "w"), indent=1)
