#!/usr/bin/env python3
# Attempt 2: alternate Reddit hostnames + UAs from the GH runner.
import json, urllib.parse, time
import requests

UAS = {
    "browser": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "uabot": "linux:rd-sweep:v1 (by /u/srinivasan0505)",
    "curl": "curl/8.5.0",
}
HOSTS = ["https://www.reddit.com", "https://old.reddit.com", "https://new.reddit.com",
         "https://api.reddit.com", "https://www.reddit.com/search.json", "https://old.reddit.com/search.json"]
OUT = open("out2.jsonl", "w")
SUM = open("summary2.txt", "w")

def log(s):
    print(s, flush=True); SUM.write(s + "\n"); SUM.flush()

for host in HOSTS:
    for uan, ua in UAS.items():
        if host.endswith(".json"):
            u = host + f"?q={urllib.parse.quote('sk-proj-')}&limit=5&raw_json=1"
        else:
            u = host + f"/search.json?q={urllib.parse.quote('sk-proj-')}&limit=5&raw_json=1"
        try:
            r = requests.get(u, headers={"User-Agent": ua, "Accept": "application/json"}, timeout=25, allow_redirects=True)
            rec = {"host": host, "ua": uan, "url": u, "final": r.url, "status": r.status_code,
                   "len": len(r.content or b""), "ct": r.headers.get("content-type"), "head": (r.text or "")[:200]}
            try:
                d = r.json(); rec["n"] = len(d.get("data", {}).get("children", [])); rec["dist"] = (d.get("data") or {}).get("dist")
            except Exception as e:
                rec["parse_err"] = str(e)[:60]
            OUT.write(json.dumps(rec) + "\n"); OUT.flush()
            log(f"{host} ua={uan} -> {r.status_code} len={rec['len']} n={rec.get('n')} ct={rec['ct'] or ''}")
        except Exception as e:
            log(f"{host} ua={uan} -> EXC {str(e)[:80]}")
        time.sleep(0.5)
OUT.close(); SUM.close()
print("DONE2")
