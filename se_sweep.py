#!/usr/bin/env python3
# Search-engine render sweep from a GitHub-Actions (Azure) runner IP.
# Queries Google/Startpage/DDG-lite/Yandex/Bing and returns parsed SERP result URLs.
import json, re, time, base64, urllib.parse, concurrent.futures as cf
import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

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

ENGINES = {
    "google":    "https://www.google.com/search?q={q}&num=50&hl=en&gbv=1&udm=14&filter=0",
    "startpage": "https://www.startpage.com/sp/search?query={q}&cat=web&language=english",
    "ddg_lite":  "https://lite.duckduckgo.com/lite/?q={q}",
    "yandex":    "https://yandex.com/search/?text={q}&lr=0",
    "bing":      "https://www.bing.com/search?q={q}&count=50&setlang=en",
}

BAD_HOST = re.compile(
    r"(google\.|gstatic|googleusercontent|startpage\.com|duckduckgo\.com|"
    r"yandex\.(com|ru|net)|bing\.com|microsoft\.com|microsoftonline|live\.com|"
    r"msn\.com|consent\.|schema\.org|w3\.org)", re.I)

CAPTCHA = re.compile(r"(captcha|unusual traffic|/sorry|verify you are human|challenge|are you a robot|showcaptcha)", re.I)


def decode_links(html):
    found = set()
    for m in re.findall(r'/url\?q=([^&"\'\s<>]+)', html):
        found.add(urllib.parse.unquote(m))
    for m in re.findall(r'/url\?url=([^&"\'\s<>]+)', html):
        found.add(urllib.parse.unquote(m))
    for m in re.findall(r'[?&]u=a1([A-Za-z0-9_\-]+)', html):
        try:
            b = m + "=" * (-len(m) % 4)
            found.add(base64.urlsafe_b64decode(b).decode("utf-8", "ignore"))
        except Exception:
            pass
    for m in re.findall(r'href="(https?://[^"\s<>]+)"', html):
        found.add(m)
    out = []
    for u in found:
        u = u.strip().rstrip(').,;')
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
    # de-dup preserving order
    seen = set(); res = []
    for u in out:
        k = u.split("#")[0]
        if k in seen:
            continue
        seen.add(k); res.append(u)
    return res[:120]


def run_one(task):
    engine, q = task
    url = ENGINES[engine].format(q=urllib.parse.quote_plus(q))
    rec = {"engine": engine, "q": q, "url": url, "status": None, "len": 0,
           "links": [], "captcha": False, "final": url, "err": None, "head": ""}
    for attempt in range(2):
        try:
            r = requests.get(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            }, timeout=14, allow_redirects=True)
            rec["status"] = r.status_code
            rec["final"] = r.url
            rec["len"] = len(r.content or b"")
            html = r.text or ""
            rec["captcha"] = bool(CAPTCHA.search(html[:20000]))
            rec["links"] = decode_links(html)
            rec["head"] = re.sub(r"\s+", " ", html[:300])
            break
        except Exception as e:
            rec["err"] = str(e)[:140]
            time.sleep(1.0 + attempt)
    return rec


def main():
    tasks = [(e, q) for e in ENGINES for q in QUERIES]
    out = open("out.jsonl", "w")
    summary = open("summary.txt", "w")
    results = []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for rec in ex.map(run_one, tasks):
            results.append(rec)
            out.write(json.dumps(rec) + "\n"); out.flush()
            s = (f"engine={rec['engine']} q={rec['q'][:45]!r} status={rec['status']} "
                 f"len={rec['len']} links={len(rec['links'])} captcha={rec['captcha']} err={rec['err']}")
            summary.write(s + "\n"); summary.flush()
            print(s, flush=True)
    out.close()
    # aggregate link list across engines
    agg = {}
    for rec in results:
        for u in rec["links"]:
            agg.setdefault(u, []).append(rec["engine"] + "|" + rec["q"])
    with open("links.txt", "w") as f:
        for u, src in sorted(agg.items()):
            f.write(u + "\t" + ";".join(src[:4]) + "\n")
    summary.write(f"TOTAL_LINKS {len(agg)} TOTAL_RECS {len(results)}\n")
    summary.close()
    print("DONE", len(agg))


if __name__ == "__main__":
    main()
