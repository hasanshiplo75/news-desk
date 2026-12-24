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

from aggregator.feeds import parse_feed, strip_source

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
# Round 2: outlets that failed for a reason other than Cloudflare, plus new candidates.
OUTLETS = [
    ("manab-zamin", "মানবজমিন", "bn", "https://mzamin.com/", []),
    ("amar-desh", "আমার দেশ", "bn", "https://www.amardesh.com.bd/", []),
    ("amader-shomoy", "আমাদের সময়", "bn", "https://www.dainikamadershomoy.com/", []),
    ("bhorer-kagoj", "ভোরের কাগজ", "bn", "https://www.bhorerkagoj.com/", []),
    ("protidiner-bd", "প্রতিদিনের বাংলাদেশ", "bn", "https://www.protidinerbangladesh.com/", []),
    ("somoy-tv", "সময় টিভি", "bn", "https://www.somoynews.tv/", []),
    ("ekattor-tv", "একাত্তর টিভি", "bn", "https://ekattor.tv/", []),
    ("rtv", "আরটিভি", "bn", "https://www.rtvonline.com/", []),
    ("bdnews24-bn", "বিডিনিউজ২৪", "bn", "https://bangla.bdnews24.com/", []),
    ("dw-bangla", "ডয়চে ভেলে বাংলা", "bn", "https://www.dw.com/bn/", ["https://rss.dw.com/xml/rss-bn-all"]),
    ("daily-star-bn", "দ্য ডেইলি স্টার বাংলা", "bn", "https://bangla.thedailystar.net/", []),
    ("ntv", "এনটিভি", "bn", "https://www.ntvbd.com/", []),
    ("voa-bangla", "ভিওএ বাংলা", "bn", "https://www.voabangla.com/", []),
    ("jaijaidin", "যায়যায়দিন", "bn", "https://www.jaijaidinbd.com", []),
    ("naya-diganta", "নয়া দিগন্ত", "bn", "https://dailynayadiganta.com/", []),
    ("dbc-news", "ডিবিসি নিউজ", "bn", "https://dbcnews.tv/", []),
    ("news24", "নিউজ টোয়েন্টিফোর", "bn", "https://www.news24bd.tv/", []),
    ("ekushey-tv", "একুশে টিভি", "bn", "https://ekusheytv.tv/", []),
    ("maasranga", "মাছরাঙা টিভি", "bn", "https://www.maasranga.tv/", []),
    ("desh-tv", "দেশ টিভি", "bn", "https://www.desh.tv/", []),
    ("gazi-tv", "গাজী টিভি", "bn", "https://gazitv.com/", []),
    ("boishakhi", "বৈশাখী টিভি", "bn", "https://www.boishakhitv.com/", []),
    ("bangla-vision", "বাংলাভিশন", "bn", "https://www.banglavision.tv/", []),
    ("the-report", "দ্য রিপোর্ট", "bn", "https://thereport24.com/", []),
    ("bd-journal", "বিডি জার্নাল", "bn", "https://www.bd-journal.com/", []),
    ("janomot", "দৈনিক জনমত", "bn", "https://dailyjanomot.com/", []),
    ("bdnews24", "bdnews24", "en", "https://bdnews24.com/", []),
    ("tbs", "The Business Standard", "en", "https://www.tbsnews.net/", []),
    ("daily-star", "The Daily Star", "en", "https://www.thedailystar.net/", []),
    ("financial-express", "The Financial Express", "en", "https://thefinancialexpress.com.bd/", []),
    ("unb", "UNB", "en", "https://unb.com.bd/", []),
    ("asian-age", "Daily Asian Age", "en", "https://dailyasianage.com/", ["https://dailyasianage.com/rss/feed.xml"]),
    ("new-nation", "The New Nation", "en", "https://thedailynewnation.com/", ["https://thedailynewnation.com/news-sitemap.xml"]),
    ("business-post", "The Business Post", "en", "https://businesspostbd.com/", []),
    ("bangladesh-post", "Bangladesh Post", "en", "https://bangladeshpost.net/", []),
    ("independent", "The Independent", "en", "https://www.theindependentbd.com/", []),
    ("daily-messenger", "Daily Messenger", "en", "https://dailymessengerbd.com/", []),
    ("dhaka-courier", "Dhaka Courier", "en", "https://dhakacourier.com.bd/", []),
]

def google_feeds() -> list:
    """The Google News feeds the real build will use, read from feeds.json."""
    data = json.load(open("feeds.json", encoding="utf-8"))["feeds"]
    return [(f["id"], f["url"]) for f in data if f.get("gnews") and f.get("enabled", True)]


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


class AnchorFinder(HTMLParser):
    """Links in the page body that look like they lead to a feed or a feed list."""

    def __init__(self, base):
        super().__init__()
        self.base, self.found = base, []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        if re.search(r"(?i)(rss|/feed|\.xml)", href) and not re.search(r"(?i)(facebook|twitter|whatsapp|youtube|mailto|linkedin)", href):
            url = urljoin(self.base, href)
            if url.startswith("http") and url not in self.found:
                self.found.append(url)


def try_feed(url: str, naive_tz: timezone) -> dict:
    """Try both name profiles. Return what happened."""
    out = {"url": url, "ok": False, "items": 0, "titled": 0, "newest_h": None, "note": "", "profile": "", "sample": "", "stale": False, "tried": {}}
    for prof in ("compat", "bot"):
        res = fetch(url, prof)
        time.sleep(0.4)
        if res["status"] == 200:
            try:
                rows = parse_feed(res["data"], naive_tz)
            except Exception as e:
                head = short(res["data"][:120].decode("utf-8", "ignore"), 90)
                out["tried"][prof] = f"200 but not a feed ({type(e).__name__}): {head}"
                out["note"] = out["tried"][prof]
                continue
            dated = [r["pub"] for r in rows if r["pub"]]
            titled = [r for r in rows if len((r["title"] or "").strip()) >= 10]
            out.update(items=len(rows), titled=len(titled), profile=prof, sample=short(titled[0]["title"], 70) if titled else "")
            if dated:
                out["newest_h"] = round((NOW - max(dated)).total_seconds() / 3600, 1)
            if out["newest_h"] is not None and out["newest_h"] > 72:
                out["stale"] = True
                out["note"] = f"stale: newest item is {out['newest_h']} h old"
                return out
            if titled:
                out["ok"] = True
                return out
            out["note"] = f"{len(rows)} items but no usable titles"
            out["tried"][prof] = out["note"]
        else:
            out["tried"][prof] = reason(res)
            out["note"] = reason(res)
    if not out["note"]:
        out["note"] = " / ".join(out["tried"].values())
    return out


def expand(url: str) -> list:
    """If a link leads to an HTML page that lists feeds, return the feed links on it."""
    res = fetch(url, "compat")
    time.sleep(0.4)
    if res["status"] != 200 or b"<html" not in res["data"][:1500].lower():
        return []
    body = res["data"].decode("utf-8", "ignore")
    found = []
    for finder in (LinkFinder(res["final"]), AnchorFinder(res["final"])):
        try:
            finder.feed(body)
        except Exception:
            pass
        found += [u for u in finder.found if u not in found]
    return found[:6]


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
    anchors = []
    home_ok = False
    for prof in ("compat", "bot"):
        h = fetch(home, prof)
        row["home_status"][prof] = h["status"] or h["error"][:40]
        time.sleep(0.4)
        if h["status"] == 200:
            home_ok = True
            body = h["data"].decode("utf-8", "ignore")
            lf, af = LinkFinder(h["final"]), AnchorFinder(h["final"])
            for finder in (lf, af):
                try:
                    finder.feed(body)
                except Exception:
                    pass
            discovered = lf.found[:6]
            anchors = [u for u in af.found if u not in discovered][:3]
            break
        row["home_reason"] = reason(h)
    row["discovered"] = discovered
    if home_ok:
        row["home_reason"] = ""
    cands = []
    for u in list(extra) + discovered:
        if u not in cands:
            cands.append(u)
    for a in anchors:
        if a not in cands:
            cands.append(a)
    if home_ok or not cands:
        for p in COMMON_PATHS:
            u = origin + p
            if u not in cands:
                cands.append(u)
    limit = 12 if home_ok else 3
    i = 0
    while i < len(cands) and i < limit + (4 if home_ok else 0):
        u = cands[i]
        i += 1
        r = try_feed(u, naive_tz)
        if not r["ok"] and not r["stale"] and u in anchors:
            for more in expand(u):
                if more not in cands:
                    cands.append(more)
                    if len(cands) > 16:
                        break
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
    ap.add_argument("--no-google", action="store_true")
    args = ap.parse_args()
    outlets = OUTLETS
    gfeeds = [] if args.no_google else google_feeds()
    if args.list:
        outlets = [tuple(x) for x in json.load(open(args.list, encoding="utf-8"))["outlets"]]
        gfeeds = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(probe_outlet, outlets))

    lines = []
    ok = [r for r in rows if r["working"]]
    bad = [r for r in rows if not r["working"]]
    lines.append(f"### Probe result: {len(ok)} outlets with a fresh working feed, {len(bad)} without\n")
    lines.append("#### Fresh working feeds\n")
    lines.append("| Outlet | Feed URL | Items | Titled | Newest (h ago) | Robots | Sample title |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in ok:
        for w in r["working"]:
            lines.append(f"| {r['id']} | {w['url']} | {w['items']} | {w['titled']} | {w['newest_h']} | {w.get('robots', '')} | {w['sample']} |")
    lines.append("\n#### Outlets with no fresh working feed\n")
    lines.append("| Outlet | Home (compat/bot) | Why | Tried |")
    lines.append("|---|---|---|---|")
    for r in bad:
        hs = f"{r['home_status'].get('compat', '')}/{r['home_status'].get('bot', '')}"
        best = next((f for f in r["failed"] if f.get("stale")), None) or (r["failed"][0] if r["failed"] else None)
        why = r.get("home_reason") or (best["note"] if best else "no feed found")
        tried = "; ".join((urlparse(f["url"]).netloc.replace("www.", "")[:18] + (urlparse(f["url"]).path or "/")) for f in r["failed"][:4])
        lines.append(f"| {r['id']} | {hs} | {short(why, 120)} | {short(tried, 110)} |")
    lines.append("\n#### Feed links advertised on home pages\n")
    for r in rows:
        if r["discovered"]:
            lines.append(f"- {r['id']}: " + ", ".join(r["discovered"][:4]))
    if gfeeds:
        lines.append("\n#### Google News feeds used by the build\n")
        lines.append("| Feed | Status | Items | Newer than 24 h | Newest (h) | Sample title |")
        lines.append("|---|---|---|---|---|---|")
        limited = False
        for gid, url in gfeeds:
            if limited:
                lines.append(f"| {gid} | skipped (Google slowed us down) | | | | |")
                continue
            res = fetch(url, "compat", timeout=20)
            time.sleep(1.0)
            items, fresh, newest, sample = 0, 0, "", ""
            if res["status"] == 200:
                try:
                    rr = parse_feed(res["data"], BD)
                    items = len(rr)
                    dated = [x["pub"] for x in rr if x["pub"]]
                    fresh = sum(1 for d in dated if (NOW - d) < timedelta(hours=24))
                    newest = round((NOW - max(dated)).total_seconds() / 3600, 1) if dated else ""
                    if rr:
                        sample = strip_source(rr[0]["title"], rr[0].get("source", ""))
                except Exception as e:
                    sample = f"parse error {e}"
            elif res["status"] in (429, 503):
                limited = True
            lines.append(f"| {gid} | {res['status'] or res['error'][:40]} | {items} | {fresh} | {newest} | {short(sample, 70)} |")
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
