#!/usr/bin/env python3
# Search-engine render sweep (round 2) from a GitHub-Actions (Azure) runner IP.
# Fixes: html.unescape before link parse (Bing html-encoded u=a1 links),
# Startpage Anubis PoW solver, Google basic-HTML via Lynx UA, Yahoo/Mojeek/Brave/Ecosia/ddg_html.
import json, re, time, base64, gzip, os, hashlib, html as htmlmod, urllib.parse
import concurrent.futures as cf
import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
UA_LYNX = "Lynx/2.8.9rel.1 libwww-FM/2.14 SSL-MM/1.4.1"

QUERIES = [
    'filetype:env "sk-proj-"',
    'filetype:env "sk-ant-"',
    'filetype:env "ANTHROPIC_API_KEY"',
    'filetype:env "GROQ_API_KEY"',
    'filetype:env "DEEPSEEK_API_KEY"',
    'filetype:env "OPENAI_API_KEY"',
    'inurl:.env "OPENAI_API_KEY"',
    'inurl:.env "AIza"',
    'inurl:docker-compose OPENAI_API_KEY',
    'inurl:.git/config flowise',
    '"sk-or-v1-"',
    '"xai-"',
    '"r8_"',
    '"rk-"',
    '"fw-"',
    '"hf_"',
    '"flowiseChatbotConfig"',
    '"sk-proj-"',
]

ENGINES = ["google_lynx", "google_chrome", "bing", "yahoo", "mojeek", "brave",
           "ecosia", "ddg_lite", "ddg_html", "yandex", "startpage"]

BAD_HOST = re.compile(
    r"(google\.|gstatic|googleusercontent|startpage\.com|duckduckgo\.com|"
    r"yandex\.(com|ru|net)|bing\.com|microsoft\.com|microsoftonline|live\.com|"
    r"msn\.com|consent\.|schema\.org|w3\.org|yahoo\.com|ecosia\.org|"
    r"mojeek\.com|brave\.com|search\.brave|anubis)", re.I)

CAPTCHA = re.compile(
    r"(captcha|unusual traffic|/sorry|verify you are human|anubis_challenge|"
    r"are you a robot|showcaptcha|challenge-platform)", re.I)


def build_url(engine, q):
    e = urllib.parse.quote_plus(q)
    return {
        "google_lynx":   f"https://www.google.com/search?q={e}&num=50&hl=en&gbv=1&udm=14&filter=0",
        "google_chrome": f"https://www.google.com/search?q={e}&num=50&hl=en&udm=14",
        "bing":          f"https://www.bing.com/search?q={e}&count=50&setlang=en",
        "yahoo":         f"https://search.yahoo.com/search?p={e}&n=50",
        "mojeek":        f"https://www.mojeek.com/search?q={e}",
        "brave":         f"https://search.brave.com/search?q={e}",
        "ecosia":        f"https://www.ecosia.org/search?q={e}",
        "ddg_lite":      f"https://lite.duckduckgo.com/lite/?q={e}",
        "ddg_html":      f"https://html.duckduckgo.com/html/?q={e}",
        "yandex":        f"https://yandex.com/search/?text={e}&lr=0",
        "startpage":     f"https://www.startpage.com/sp/search?query={e}&cat=web&language=english",
    }[engine]


def solve_anubis(sess, html, orig_url, ua):
    m = re.search(r'<script[^>]*id="anubis_challenge"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    try:
        j = json.loads(m.group(1))
        ch = j["challenge"]; rules = j["rules"]
        rd = ch["randomData"]; diff = int(rules["difficulty"]); cid = ch["id"]
    except Exception:
        return None
    target = "0" * diff
    t0 = time.time(); nonce = 0
    while nonce < 200000000:
        h = hashlib.sha256((rd + str(nonce)).encode()).hexdigest()
        if h.startswith(target):
            break
        nonce += 1
    elapsed = int((time.time() - t0) * 1000)
    base = ""
    bp = re.search(r'<script[^>]*id="anubis_base_prefix"[^>]*>(.*?)</script>', html, re.S)
    if bp:
        try: base = json.loads(bp.group(1)) or ""
        except Exception: base = ""
    host = urllib.parse.urlparse(orig_url).netloc
    passurl = (f"https://{host}{base}/.within.website/x/cmd/anubis/api/pass-challenge"
               f"?id={cid}&response={h}&nonce={nonce}"
               f"&redir={urllib.parse.quote(orig_url, safe='')}&elapsedTime={elapsed}")
    try:
        r = sess.get(passurl, headers={"User-Agent": ua}, timeout=14, allow_redirects=True)
        return r
    except Exception:
        return None


def decode_links(html):
    h = htmlmod.unescape(html)
    found = set()
    for m in re.finditer(r'/url\?q=([^&"\'\s<>]+)', h):
        found.add(urllib.parse.unquote(m.group(1)))
    for m in re.finditer(r'/url\?url=([^&"\'\s<>]+)', h):
        found.add(urllib.parse.unquote(m.group(1)))
    for m in re.finditer(r'[?&]u=a1([A-Za-z0-9_\-]+)', h):
        try:
            b = m.group(1); b += "=" * (-len(b) % 4)
            found.add(base64.urlsafe_b64decode(b).decode("utf-8", "ignore"))
        except Exception:
            pass
    for m in re.finditer(r'uddg=([A-Za-z0-9%_.~!*\'()\-]+)', h):
        found.add(urllib.parse.unquote(m.group(1)))
    for m in re.finditer(r'href="(https?://[^"\s<>]+)"', h):
        found.add(m.group(1))
    if not found:
        for m in re.finditer(r'https?://[^"\'\s<>\\]+', h):
            found.add(m.group(0))
    out = []
    for u in found:
        u = u.strip().rstrip(').,;').strip('"')
        if not u.lower().startswith("http"):
            continue
        try:
            host = urllib.parse.urlparse(u).netloc or ""
        except Exception:
            continue
        if not host or BAD_HOST.search(host):
            continue
        if len(u) > 400:
            continue
        out.append(u)
    seen = set(); res = []
    for u in out:
        k = u.split("#")[0]
        if k in seen: continue
        seen.add(k); res.append(u)
    return res[:150]


def fetch(engine, q, sess=None):
    url = build_url(engine, q)
    ua = UA_LYNX if engine == "google_lynx" else UA
    s = sess if sess is not None else requests.Session()
    r = s.get(url, headers={"User-Agent": ua,
                            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                            "Accept-Language": "en-US,en;q=0.9"}, timeout=14, allow_redirects=True)
    html = r.text or ""
    if "anubis_challenge" in html:
        r2 = solve_anubis(s, html, url, ua)
        if r2 is not None:
            html = r2.text or ""
            r = r2
            if "anubis_challenge" in html or len(html) < 2000:
                try:
                    r = s.get(url, headers={"User-Agent": ua}, timeout=14)
                    html = r.text or ""
                except Exception:
                    pass
    return r, html


def pack(engine, q, r, html, err=None):
    rec = {"engine": engine, "q": q, "status": getattr(r, "status_code", None),
           "len": len(html), "final": getattr(r, "url", None),
           "links": decode_links(html) if html else [],
           "captcha": bool(CAPTCHA.search(html[:40000])) if html else False,
           "err": err, "head": re.sub(r"\s+", " ", html[:240])}
    rec["n_links"] = len(rec["links"])
    return rec


def main():
    os.makedirs("se_diag", exist_ok=True)
    out = open("se_out.jsonl", "w")
    summary = open("se_summary.txt", "w")
    results = []
    sp_session = requests.Session()

    def task(engine_q):
        engine, q = engine_q
        try:
            r, html = fetch(engine, q)
            rec = pack(engine, q, r, html)
        except Exception as e:
            rec = pack(engine, q, None, "", err=str(e)[:140])
        return rec

    tasks = [(e, q) for e in ENGINES if e != "startpage" for q in QUERIES]
    with cf.ThreadPoolExecutor(max_workers=10) as ex:
        for rec in ex.map(task, tasks):
            results.append(rec)
            out.write(json.dumps(rec) + "\n"); out.flush()
            summary.write(f"engine={rec['engine']} q={rec['q'][:42]!r} status={rec['status']} "
                          f"len={rec['len']} links={rec['n_links']} captcha={rec['captcha']} err={rec['err']}\n")
            summary.flush()
            print(rec["engine"], rec["status"], rec["len"], rec["n_links"], flush=True)
            if rec["q"] == QUERIES[0]:
                with gzip.open(f"se_diag/{rec['engine']}_q0.html.gz", "wt", encoding="utf-8") as f:
                    f.write(rec["head"] + "\n---\n")
        # startpage sequentially with one session (solve Anubis once)
        for q in QUERIES:
            try:
                r, html = fetch("startpage", q, sp_session)
                rec = pack("startpage", q, r, html)
            except Exception as e:
                rec = pack("startpage", q, None, "", err=str(e)[:140])
            results.append(rec)
            out.write(json.dumps(rec) + "\n"); out.flush()
            summary.write(f"engine=startpage q={rec['q'][:42]!r} status={rec['status']} "
                          f"len={rec['len']} links={rec['n_links']} captcha={rec['captcha']} err={rec['err']}\n")
            summary.flush()
            if q == QUERIES[0]:
                with gzip.open("se_diag/startpage_q0.html.gz", "wt", encoding="utf-8") as f:
                    f.write(html[:5000])
    # also diag full bodies for google_lynx/bing first query
    # (already limited head above; write full raw for round2 diagnosis via out.jsonl links)
    out.close()
    agg = {}
    for rec in results:
        for u in rec["links"]:
            agg.setdefault(u, []).append(rec["engine"] + "|" + rec["q"])
    with open("se_links.txt", "w") as f:
        for u, src in sorted(agg.items()):
            f.write(u + "\t" + ";".join(src[:4]) + "\n")
    summary.write(f"TOTAL_LINKS {len(agg)} TOTAL_RECS {len(results)}\n")
    summary.close()
    print("DONE", len(agg))


if __name__ == "__main__":
    main()
