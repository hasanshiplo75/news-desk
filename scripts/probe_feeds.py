"""Test news feeds from THIS machine and say why they fail.

Run it on GitHub Actions, because that is where the real build runs:
    PYTHONPATH=. python scripts/probe_feeds.py

It is polite. It reads each outlet's home page once, follows the feed links
the outlet itself advertises, tries a few standard feed paths, and stops
after two working feeds. It also reads robots.txt and reports it.
It does not try to get around any block. It only reports the reason.
"""
import argparse
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from aggregator.feeds import parse_feed

SITE = "https://hasanshiplo75.github.io/news-desk/"
BOT_UA = json.load(open("config.json", encoding="utf-8"))["user_agent"]
ACCEPT = "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, text/html;q=0.8, */*;q=0.5"
PROFILES = {
    # Our own name, exactly as the real build sends it.
    "bot": {"User-Agent": BOT_UA, "Accept": ACCEPT, "Accept-Encoding": "gzip"},
    # The usual honest way for a bot to introduce itself: still says who it is and where to read about it.
    "compat": {
        "User-Agent": f"Mozilla/5.0 (compatible; NewsDeskBot/1.0; +{SITE})",
        "Accept": ACCEPT,
        "Accept-Language": "bn,en;q=0.8",
        "Accept-Encoding": "gzip",
    },
}
COMMON_PATHS = ["/rss.xml", "/feed", "/feed/", "/rss", "/rss/rss.xml", "/feeds/rss.xml", "/news-sitemap.xml"]
SHOW_HEADERS = ["server", "via", "cf-ray", "cf-mitigated", "x-sucuri-id", "x-cdn", "x-cache", "x-akamai-request-id", "location"]
MAX_BODY = 2 * 1024 * 1024
NOW = datetime.now(timezone.utc)
BD = timezone(timedelta(hours=6))

# id, name, language, home page, extra feed URLs worth trying first
OUTLETS = [
    ("prothom-alo", "প্রথম আলো", "bn", "https://www.prothomalo.com/", ["https://www.prothomalo.com/feed/"]),
    ("bangla-tribune", "বাংলা ট্রিবিউন", "bn", "https://www.banglatribune.com/", ["https://www.banglatribune.com/feed"]),
    ("jagonews24", "জাগো নিউজ", "bn", "https://www.jagonews24.com/", ["https://www.jagonews24.com/rss/rss.xml"]),
    ("dhaka-post", "ঢাকা পোস্ট", "bn", "https://www.dhakapost.com/", ["https://www.dhakapost.com/rss/rss.xml"]),
    ("daily-bangladesh", "ডেইলি বাংলাদেশ", "bn", "https://www.daily-bangladesh.com/", ["https://www.daily-bangladesh.com/rss/rss.xml"]),
    ("kaler-kantho", "কালের কণ্ঠ", "bn", "https://www.kalerkantho.com/", ["https://www.kalerkantho.com/rss.xml"]),
    ("jugantor", "যুগান্তর", "bn", "https://www.jugantor.com/", ["https://www.jugantor.com/feed/rss.xml"]),
    ("samakal", "সমকাল", "bn", "https://samakal.com/", ["https://samakal.com/rss.xml"]),
    ("ittefaq", "ইত্তেফাক", "bn", "https://www.ittefaq.com.bd/", []),
    ("janakantha", "জনকণ্ঠ", "bn", "https://www.dailyjanakantha.com/", []),
    ("naya-diganta", "নয়া দিগন্ত", "bn", "https://www.dailynayadiganta.com/", []),
    ("manab-zamin", "মানবজমিন", "bn", "https://mzamin.com/", []),
    ("amar-desh", "আমার দেশ", "bn", "https://www.amardesh.com/", []),
    ("amader-shomoy", "আমাদের সময়", "bn", "https://www.dainikamadershomoy.com/", []),
    ("inqilab", "ইনকিলাব", "bn", "https://dailyinqilab.com/", []),
    ("sangbad", "সংবাদ", "bn", "https://sangbad.net.bd/", []),
    ("bd-pratidin", "বাংলাদেশ প্রতিদিন", "bn", "https://www.bd-pratidin.com/", []),
    ("banglanews24", "বাংলানিউজ২৪", "bn", "https://www.banglanews24.com/", []),
    ("risingbd", "রাইজিংবিডি", "bn", "https://www.risingbd.com/", []),
    ("bdnews24-bn", "বিডিনিউজ২৪", "bn", "https://bangla.bdnews24.com/", []),
    ("daily-star-bn", "দ্য ডেইলি স্টার বাংলা", "bn", "https://bangla.thedailystar.net/", []),
    ("dhaka-tribune-bn", "ঢাকা ট্রিবিউন বাংলা", "bn", "https://bangla.dhakatribune.com/", []),
    ("kalbela", "কালবেলা", "bn", "https://www.kalbela.com/", []),
    ("ajker-patrika", "আজকের পত্রিকা", "bn", "https://www.ajkerpatrika.com/", []),
    ("bhorer-kagoj", "ভোরের কাগজ", "bn", "https://www.bhorerkagoj.com/", []),
    ("desh-rupantor", "দেশ রূপান্তর", "bn", "https://www.deshrupantor.com/", []),
    ("protidiner-bd", "প্রতিদিনের বাংলাদেশ", "bn", "https://www.protidinerbangladesh.com/", []),
    ("jaijaidin", "যায়যায়দিন", "bn", "https://www.jaijaidinbd.com/", []),
    ("somoy-tv", "সময় টিভি", "bn", "https://www.somoynews.tv/", []),
    ("jamuna-tv", "যমুনা টিভি", "bn", "https://jamuna.tv/", []),
    ("channel-i", "চ্যানেল আই", "bn", "https://www.channelionline.com/", []),
    ("ekattor-tv", "একাত্তর টিভি", "bn", "https://ekattor.tv/", []),
    ("ntv", "এনটিভি", "bn", "https://www.ntvbd.com/", []),
    ("rtv", "আরটিভি", "bn", "https://www.rtvonline.com/", []),
    ("independent-tv", "ইন্ডিপেন্ডেন্ট টিভি", "bn", "https://www.itvbd.com/", []),
    ("dbc-news", "ডিবিসি নিউজ", "bn", "https://www.dbcnews.tv/", []),
    ("bbc-bangla", "বিবিসি বাংলা", "bn", "https://www.bbc.com/bengali", ["https://feeds.bbci.co.uk/bengali/rss.xml"]),
    ("dw-bangla", "ডয়চে ভেলে বাংলা", "bn", "https://www.dw.com/bn/", ["https://rss.dw.com/xml/rss-bn-all"]),
    ("voa-bangla", "ভিওএ বাংলা", "bn", "https://www.voabangla.com/", []),
    ("bss-bn", "বাসস বাংলা", "bn", "https://www.bssnews.net/bangla", []),
    ("prothom-alo-en", "Prothom Alo English", "en", "https://en.prothomalo.com/", ["https://en.prothomalo.com/feed/"]),
    ("dhaka-tribune", "Dhaka Tribune", "en", "https://www.dhakatribune.com/", ["https://www.dhakatribune.com/articles.rss"]),
    ("tbs", "The Business Standard", "en", "https://www.tbsnews.net/", ["https://www.tbsnews.net/rss.xml"]),
    ("daily-star", "The Daily Star", "en", "https://www.thedailystar.net/", ["https://www.thedailystar.net/frontpage/rss.xml", "https://www.thedailystar.net/rss.xml"]),
    ("bdnews24", "bdnews24", "en", "https://bdnews24.com/", []),
    ("new-age", "New Age", "en", "https://www.newagebd.net/", []),
    ("independent", "The Independent", "en", "https://www.theindependentbd.com/", []),
    ("financial-express", "The Financial Express", "en", "https://thefinancialexpress.com.bd/", []),
    ("daily-sun", "Daily Sun", "en", "https://www.daily-sun.com/", []),
    ("observer", "Daily Observer", "en", "https://www.observerbd.com/", []),
    ("bss", "BSS", "en", "https://www.bssnews.net/", []),
    ("unb", "UNB", "en", "https://unb.com.bd/", []),
    ("new-nation", "The New Nation", "en", "https://thedailynewnation.com/", []),
    ("asian-age", "Daily Asian Age", "en", "https://dailyasianage.com/", []),
    ("bangladesh-post", "Bangladesh Post", "en", "https://bangladeshpost.net/", []),
    ("business-post", "The Business Post", "en", "https://businesspostbd.com/", []),
    ("netra-news", "Netra News", "en", "https://netra.news/", []),
    ("jagonews24-en", "Jagonews24 English", "en", "https://www.jagonews24.com/english", []),
    ("risingbd-en", "RisingBD English", "en", "https://www.risingbd.com/english", []),
    ("bangla-tribune-en", "Bangla Tribune English", "en", "https://en.banglatribune.com/", []),
    ("daily-bangladesh-en", "Daily Bangladesh English", "en", "https://en.daily-bangladesh.com/", []),
    ("kaler-kantho-en", "Kaler Kantho English", "en", "https://www.kalerkantho.com/english", []),
]

# Aggregator feeds that might fill the gap for outlets that block our servers.
GNEWS = [
    ("gnews-top-bd-bn", "https://news.google.com/rss?hl=bn&gl=BD&ceid=BD:bn"),
    ("gnews-top-bd-en", "https://news.google.com/rss?hl=en-BD&gl=BD&ceid=BD:en"),
    ("gnews-site-jugantor", "https://news.google.com/rss/search?q=site:jugantor.com+when:1d&hl=bn&gl=BD&ceid=BD:bn"),
    ("gnews-site-samakal", "https://news.google.com/rss/search?q=site:samakal.com+when:1d&hl=bn&gl=BD&ceid=BD:bn"),
    ("gnews-site-kalerkantho", "https://news.google.com/rss/search?q=site:kalerkantho.com+when:1d&hl=bn&gl=BD&ceid=BD:bn"),
    ("gnews-site-dhakatribune", "https://news.google.com/rss/search?q=site:dhakatribune.com+when:1d&hl=en-BD&gl=BD&ceid=BD:en"),
]


def short(text: str, n: int = 160) -> str:
    return re.sub(r"\s+", " ", text or "").strip().replace("|", "/")[:n]


def fetch(url: str, profile: str, timeout: int = 12, want_body: bool = True) -> dict:
    req = urllib.request.Request(url, headers=PROFILES[profile])
    res = {"url": url, "profile": profile, "status": 0, "ctype": "", "data": b"", "headers": {}, "error": "", "final": url}
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            res["status"] = r.status
            res["final"] = r.geturl()
            res["ctype"] = r.headers.get("Content-Type", "")
            raw = r.read(MAX_BODY)
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read(MAX_BODY)
            res["data"] = raw
            res["headers"] = {k: r.headers.get(k, "") for k in SHOW_HEADERS if r.headers.get(k)}
    except urllib.error.HTTPError as e:
        res["status"] = e.code
        res["ctype"] = e.headers.get("Content-Type", "") if e.headers else ""
        try:
            raw = e.read(8192)
            if e.headers and e.headers.get("Content-Encoding") == "gzip":
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read(8192)
        except Exception:
            raw = b""
        res["data"] = raw
        res["headers"] = {k: e.headers.get(k, "") for k in SHOW_HEADERS if e.headers and e.headers.get(k)}
    except Exception as e:  # timeouts, DNS, TLS, resets
        res["error"] = f"{type(e).__name__}: {e}"[:140]
    res["ms"] = int((time.time() - t0) * 1000)
    return res


def reason(res: dict) -> str:
    """One plain line saying what went wrong."""
    s, body = res["status"], res["data"][:4000].decode("utf-8", "ignore").lower()
    h = {k: v.lower() for k, v in res["headers"].items()}
    if not s:
        err = res["error"]
        if "timed out" in err.lower():
            return "no answer (timeout): the server drops or ignores GitHub's address range"
        return f"connection failed: {err}"
    server = h.get("server", "")
    if s in (403, 429, 503):
        if "cf-mitigated" in h or "just a moment" in body or "cf-chl" in body:
            return f"{s} Cloudflare challenge page (bot check)"
        if "cloudflare" in server or "cf-ray" in h:
            return f"{s} Cloudflare firewall block"
        if "sucuri" in body or "x-sucuri-id" in h:
            return f"{s} Sucuri firewall block"
        if "akamai" in server or "reference&#32;" in body or "akamai" in body:
            return f"{s} Akamai firewall block"
        if "captcha" in body:
            return f"{s} captcha page"
        return f"{s} blocked by server ({short(h.get('server', 'unknown server'), 30)}): {short(body, 90)}"
    if s == 404:
        return "404 not found (wrong feed address)"
    if s in (301, 302, 307, 308):
        return f"{s} redirect to {h.get('location', '?')}"
    if s == 200:
        return "200 but not a feed"
    return f"HTTP {s}"


class LinkFinder(HTMLParser):
    def __init__(self, base):
        super().__init__()
        self.base, self.found = base, []

    def handle_starttag(self, tag, attrs):
        if tag != "link":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        if "alternate" in a.get("rel", "").lower() and re.search(r"(rss|atom|xml)", a.get("type", "").lower()) and a.get("href"):
            url = urljoin(self.base, a["href"])
            if url not in self.found:
                self.found.append(url)


def try_feed(url: str, naive_tz: timezone) -> dict:
    """Try both name profiles. Return what happened."""
    out = {"url": url, "ok": False, "items": 0, "newest_h": None, "note": "", "profile": "", "tried": {}}
    for prof in ("compat", "bot"):
        res = fetch(url, prof)
        time.sleep(0.4)
        if res["status"] == 200:
            try:
                rows = parse_feed(res["data"], naive_tz)
            except Exception as e:
                out["tried"][prof] = f"200 but not a feed ({type(e).__name__})"
                continue
            dated = [r["pub"] for r in rows if r["pub"]]
            out.update(ok=bool(rows), items=len(rows), profile=prof)
            if dated:
                out["newest_h"] = round((NOW - max(dated)).total_seconds() / 3600, 1)
            out["tried"][prof] = f"ok {len(rows)} items"
            if rows:
                return out
            out["tried"][prof] = "200 but empty feed"
        else:
            out["tried"][prof] = reason(res)
            out["note"] = reason(res)
    if not out["note"]:
        out["note"] = " / ".join(out["tried"].values())
    return out


def probe_outlet(spec):
    oid, name, lang, home, extra = spec
    naive_tz = BD
    row = {"id": oid, "name": name, "lang": lang, "home": home, "home_status": {}, "robots": "", "working": [], "failed": [], "discovered": []}
    origin = "{0.scheme}://{0.netloc}".format(urlparse(home))
    # robots.txt
    rp = urllib.robotparser.RobotFileParser()
    rres = fetch(origin + "/robots.txt", "compat", timeout=10)
    if rres["status"] == 200:
        rp.parse(rres["data"].decode("utf-8", "ignore").splitlines())
    else:
        rp = None
        row["robots"] = f"robots.txt: {rres['status'] or 'no answer'}"
    time.sleep(0.4)
    # home page
    discovered = []
    home_ok = False
    for prof in ("compat", "bot"):
        h = fetch(home, prof)
        row["home_status"][prof] = h["status"] or h["error"][:40]
        time.sleep(0.4)
        if h["status"] == 200:
            home_ok = True
            lf = LinkFinder(h["final"])
            try:
                lf.feed(h["data"].decode("utf-8", "ignore"))
            except Exception:
                pass
            discovered = lf.found[:6]
            break
        row["home_reason"] = reason(h)
    row["discovered"] = discovered
    if home_ok:
        row["home_reason"] = ""
    cands = []
    for u in list(extra) + discovered:
        if u not in cands:
            cands.append(u)
    if home_ok or not cands:
        for p in COMMON_PATHS:
            u = origin + p
            if u not in cands:
                cands.append(u)
    limit = 8 if home_ok else 3
    for u in cands[:limit]:
        r = try_feed(u, naive_tz)
        if r["ok"]:
            allowed = "?" if rp is None else ("yes" if rp.can_fetch("*", u) and rp.can_fetch("NewsDeskBot", u) else "NO")
            r["robots"] = allowed
            row["working"].append(r)
            if len(row["working"]) >= 2:
                break
        else:
            row["failed"].append(r)
    if rp is not None:
        row["robots"] = "ok"
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", help="JSON file with outlets, to override the built-in list (for tests)")
    ap.add_argument("--workers", type=int, default=10)
    args = ap.parse_args()
    outlets = OUTLETS
    gnews = GNEWS
    if args.list:
        outlets = [tuple(x) for x in json.load(open(args.list, encoding="utf-8"))["outlets"]]
        gnews = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(probe_outlet, outlets))

    lines = []
    ok = [r for r in rows if r["working"]]
    bad = [r for r in rows if not r["working"]]
    lines.append(f"### Probe result: {len(ok)} outlets with a working feed, {len(bad)} without\n")
    lines.append("#### Working feeds\n")
    lines.append("| Outlet | Lang | Feed URL | Items | Newest (h ago) | Robots | Needs |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in ok:
        for w in r["working"]:
            lines.append(
                f"| {r['id']} | {r['lang']} | {w['url']} | {w['items']} | {w['newest_h']} | {w.get('robots', '')} | {w['profile']} |"
            )
    lines.append("\n#### Outlets with no working feed\n")
    lines.append("| Outlet | Home page (compat/bot) | Why | Tried |")
    lines.append("|---|---|---|---|")
    for r in bad:
        hs = f"{r['home_status'].get('compat', '')}/{r['home_status'].get('bot', '')}"
        why = r.get("home_reason") or (r["failed"][0]["note"] if r["failed"] else "no feed found")
        tried = "; ".join(f"{urlparse(f['url']).path or '/'}" for f in r["failed"][:5])
        lines.append(f"| {r['id']} | {hs} | {short(why, 110)} | {short(tried, 80)} |")
    lines.append("\n#### Feeds advertised on home pages (not counted above if they failed)\n")
    for r in rows:
        if r["discovered"]:
            lines.append(f"- {r['id']}: " + ", ".join(r["discovered"][:4]))
    if gnews:
        lines.append("\n#### Google News fallback test\n")
        lines.append("| Query | Status | Items | Has source tag | Sample title | Sample link |")
        lines.append("|---|---|---|---|---|---|")
        for gid, url in gnews:
            res = fetch(url, "compat", timeout=15)
            time.sleep(0.5)
            items, sample, link, has_src = 0, "", "", False
            if res["status"] == 200:
                try:
                    rr = parse_feed(res["data"], BD)
                    items = len(rr)
                    if rr:
                        sample, link = rr[0]["title"], rr[0]["link"]
                    has_src = b"<source" in res["data"]
                except Exception as e:
                    sample = f"parse error {e}"
            lines.append(f"| {gid} | {res['status'] or res['error'][:40]} | {items} | {has_src} | {short(sample, 90)} | {short(link, 70)} |")
    text = "\n".join(lines) + "\n"
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text)
    json.dump(rows, open("probe_result.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
