#!/usr/bin/env python3
# Reddit pure-prefix sweep from a GitHub-Actions (Azure) runner IP.
import json, re, time, urllib.parse, sys
import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept": "application/json, text/plain, */*",
                  "Accept-Language": "en-US,en;q=0.9"})

PREFIXES = ["sk-proj-", "sk-ant-", "sk-", "sk-or-v1-", "gsk_", "hf_", "AIza",
            "xai-", "r8_", "rk_", "rk-", "fw-", "fw_", "DEEPSEEK_API_KEY=sk", "OPENAI_API_KEY=sk"]
SUBS = ["LocalLLaMA", "OpenAI", "selfhosted", "n8n", "flowise", "LocalLLM", "docker"]

FULL = re.compile(
    r"(sk-proj-[A-Za-z0-9_-]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|sk-or-v1-[A-Za-z0-9_-]{40,}|"
    r"gsk_[A-Za-z0-9]{40,}|hf_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_-]{35}|"
    r"xai-[A-Za-z0-9]{30,}|r8_[A-Za-z0-9]{25,}|rk-[A-Za-z0-9]{20,}|"
    r"fw_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})")
PLACE = re.compile(r"(xxxx|your|myApiKey|api-key|sk-1234|1234567890|abcdef|placeholder|REDACTED|"
                   r"dummy|sk-\.\.\.|example|changeme|xxxxx|sk-proj-abc|sk-ant-abc)", re.I)

HOSTS = ["https://www.reddit.com", "https://old.reddit.com"]
OUT = open("out.jsonl", "w")
SUMMARY = open("summary.txt", "w")


def get(url, tries=2, timeout=25):
    for i in range(tries):
        try:
            r = S.get(url, timeout=timeout)
            return r
        except Exception as e:
            err = str(e)[:120]
            time.sleep(1.5 + i * 2)
    return None


def scan_text(txt):
    out = []
    for m in FULL.findall(txt or ""):
        if len(m) >= 22 and not PLACE.search(m) and len(set(m)) >= 8:
            out.append(m)
    return out


seen_items = {}
for pre in PREFIXES:
    targets = [(None, f"/search.json?q={urllib.parse.quote(pre)}&sort=new&limit=100&raw_json=1")]
    for sub in SUBS:
        targets.append((sub, f"/r/{sub}/search.json?q={urllib.parse.quote(pre)}&restrict_sr=1&sort=new&limit=100&raw_json=1"))
    for sub, path in targets:
        u = HOSTS[0] + path
        r = get(u)
        rec = {"prefix": pre, "sub": sub, "url": u, "status": None, "n": 0, "dist": None, "keys": [], "host": HOSTS[0]}
        if r is not None:
            rec["status"] = r.status_code
            rec["len"] = len(r.content or b"")
            try:
                d = r.json()
                ch = d.get("data", {}).get("children", [])
                rec["n"] = len(ch)
                rec["dist"] = (d.get("data", {}) or {}).get("dist")
                items = []
                for c in ch:
                    dd = c.get("data", {}) or {}
                    pid = dd.get("id", "")
                    txt = (dd.get("title", "") + "\n" + (dd.get("selftext") or "") + "\n" + (dd.get("url") or ""))
                    items.append({"id": pid, "sub": dd.get("subreddit"), "author": dd.get("author"),
                                  "title": dd.get("title", "")[:300], "selftext": (dd.get("selftext") or "")[:3000],
                                  "permalink": dd.get("permalink", ""), "created_utc": dd.get("created_utc")})
                    ks = scan_text(txt)
                    for k in ks:
                        rec["keys"].append(k)
                    if pid and pid not in seen_items:
                        seen_items[pid] = {"sub": dd.get("subreddit"), "title": dd.get("title", "")[:200],
                                           "selftext": (dd.get("selftext") or ""), "permalink": dd.get("permalink", "")}
                rec["items"] = items
            except Exception as e:
                rec["parse_err"] = str(e)[:100]
                rec["body_head"] = (r.text or "")[:200]
        else:
            rec["status"] = "ERR"
        OUT.write(json.dumps(rec) + "\n"); OUT.flush()
        s = f"q={pre} sub={sub or 'ALL'} status={rec.get('status')} n={rec.get('n')} dist={rec.get('dist')} keys={len(rec.get('keys', []))} len={rec.get('len')}"
        print(s, flush=True); SUMMARY.write(s + "\n"); SUMMARY.flush()
        if rec.get("keys"):
            for k in rec["keys"]:
                SUMMARY.write("KEY\t" + k + "\n"); SUMMARY.flush()
        time.sleep(0.4)

# follow-up: fetch top comments for items that are likely relevant (contain a key or key-ish prefix)
cand = [pid for pid, v in seen_items.items()
        if FULL.search((v.get("selftext") or "") + " " + (v.get("title") or ""))]
SUMMARY.write(f"SEE_ITEMS {len(seen_items)} CAND {len(cand)}\n")
for pid in cand[:80]:
    for base in ["https://www.reddit.com"]:
        try:
            r = S.get(f"{base}/comments/{pid}.json?limit=20&raw_json=1", timeout=25)
            if r.status_code != 200:
                continue
            d = r.json()
            texts = []
            for lst in d:
                for c in (lst.get("data", {}).get("children", []) or []):
                    dd = c.get("data", {}) or {}
                    texts.append((dd.get("body") or "") + "\n" + (dd.get("selftext") or ""))
            ks = scan_text("\n".join(texts))
            OUT.write(json.dumps({"comments_for": pid, "status": r.status_code, "keys": ks}) + "\n")
            OUT.flush()
            if ks:
                SUMMARY.write(f"COMMENT_KEYS {pid} {ks}\n"); SUMMARY.flush()
        except Exception as e:
            SUMMARY.write(f"COMMENT_ERR {pid} {str(e)[:80]}\n"); SUMMARY.flush()
        break
    time.sleep(0.3)

OUT.close(); SUMMARY.close()
print("DONE")
