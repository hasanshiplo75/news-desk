"""The lead story: one big banner with a photo and a short summary. No AI.

The photo and the summary come from the publishers themselves:
1. first from their RSS feed (many feeds carry a picture and a summary line);
2. if a feed gave none, from the story page of an outlet we read directly
   (the page's og:image and og:description tags, which exist for sharing).
We never copy the article text. The photo is linked from the publisher's site, not stored here,
and the banner credits the outlet.
"""
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from html.parser import HTMLParser
from urllib import robotparser
from urllib.parse import urlsplit, urljoin

from .feeds import clean_desc, clean_img, download

NEGATIVE_HOURS = 3  # do not ask the same page again for this long after a miss
KEEP_DAYS = 3
MAX_META = 300


class _Meta(HTMLParser):
    """Collect share tags from the <head> of a page, then stop."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = {}
        self.done = False

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        key = (a.get("property") or a.get("name") or "").lower()
        if key and a.get("content") and key not in self.tags:
            self.tags[key] = a["content"]

    def handle_endtag(self, tag):
        if tag == "head":
            self.done = True


def extract_meta(page: bytes, base_url: str = "") -> dict:
    """Read og:image and og:description out of a page's head."""
    parser = _Meta()
    text = page[:400_000].decode("utf-8", "ignore")
    head_end = text.lower().find("</head>")
    try:
        parser.feed(text[: head_end if head_end != -1 else len(text)])
    except Exception:  # a broken page must not break the build
        pass
    t = parser.tags
    img = t.get("og:image") or t.get("og:image:url") or t.get("twitter:image") or t.get("twitter:image:src") or ""
    if img and base_url:
        img = urljoin(base_url, img)
    desc = t.get("og:description") or t.get("twitter:description") or t.get("description") or ""
    return {"img": clean_img(img), "desc": clean_desc(desc)}


_robots = {}


def allowed_by_robots(url: str, user_agent: str) -> bool:
    """Respect robots.txt. If it cannot be read, do not fetch."""
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    rp = _robots.get(base)
    if rp is None:
        rp = robotparser.RobotFileParser()
        try:
            raw = download(base + "/robots.txt", user_agent, timeout=8)
            rp.parse(raw.decode("utf-8", "ignore").splitlines())
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):
                rp.parse([])  # no robots.txt means no limits
            else:
                rp = False
        except Exception:
            rp = False
        _robots[base] = rp
    return bool(rp) and rp.can_fetch(user_agent, url)


def fetch_meta(url: str, user_agent: str, timeout: int = 12) -> dict:
    if not allowed_by_robots(url, user_agent):
        return {"img": "", "desc": ""}
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "text/html,*/*;q=0.5"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(400_000)
    return extract_meta(raw, url)


def find_media(cluster: dict, direct_ids: set, cache: dict, now: datetime, user_agent: str,
               fetch=None, max_fetch: int = 6) -> dict:
    """Best photo and summary for one story group. Returns {'img','credit','desc'} (empty strings if none)."""
    arts = sorted(cluster["articles"], key=lambda a: a["pub"], reverse=True)
    img = credit = desc = ""
    for a in arts:
        if not img and a.get("img"):
            img, credit = a["img"], a["outlet"]
    descs = [a["desc"] for a in arts if a.get("desc")]
    if descs:
        desc = max(descs, key=len)
    if (not img or not desc) and fetch is not None:
        tried, seen_outlets = 0, set()
        for a in arts:
            if tried >= max_fetch or (img and desc):
                break
            if a["outlet"] not in direct_ids or a["outlet"] in seen_outlets:
                continue
            seen_outlets.add(a["outlet"])
            got = cache.get(a["url"])
            if got is not None and (got.get("img") or got.get("desc")):
                pass
            elif got is not None and datetime.fromisoformat(got["t"]) > now - timedelta(hours=NEGATIVE_HOURS):
                continue
            else:
                tried += 1
                try:
                    got = dict(fetch(a["url"], user_agent))
                except Exception:
                    continue  # network trouble: try again next run
                got["t"] = now.isoformat()
                cache[a["url"]] = got
            if not img and got.get("img"):
                img, credit = got["img"], a["outlet"]
            if not desc and got.get("desc"):
                desc = got["desc"]
    return {"img": img, "credit": credit if img else "", "desc": desc}


def find_summary(cluster: dict, direct_ids: set, cache: dict, now: datetime, user_agent: str,
                 fetch=None, budget: dict = None) -> dict:
    """Short summary for one story page: {'desc','credit'} (empty strings if none).

    It uses, in this order: a summary line from an RSS feed, a summary already read from a story page,
    and, only if `fetch` is given and the shared `budget` has room, the share tag of one outlet's own page.
    Google News links are never opened here."""
    arts = sorted(cluster["articles"], key=lambda a: a["pub"], reverse=True)
    found = [(a["desc"], a["outlet"]) for a in arts if a.get("desc")]
    for a in arts:
        got = cache.get(a["url"])
        if got and got.get("desc"):
            found.append((got["desc"], a["outlet"]))
    if found:
        desc, credit = max(found, key=lambda f: len(f[0]))
        return {"desc": desc, "credit": credit}
    if fetch is None or budget is None:
        return {"desc": "", "credit": ""}
    seen_outlets = set()
    for a in arts:
        if budget["left"] <= 0:
            break
        if a["outlet"] not in direct_ids or a["outlet"] in seen_outlets:
            continue
        seen_outlets.add(a["outlet"])
        got = cache.get(a["url"])
        if got is not None and datetime.fromisoformat(got["t"]) > now - timedelta(hours=NEGATIVE_HOURS):
            continue  # asked recently and found nothing
        budget["left"] -= 1
        try:
            got = dict(fetch(a["url"], user_agent))
        except Exception:
            continue  # network trouble: try again next run
        got["t"] = now.isoformat()
        cache[a["url"]] = got
        if got.get("desc"):
            return {"desc": got["desc"], "credit": a["outlet"]}
    return {"desc": "", "credit": ""}


def pick(lb: dict, clusters: list, direct_ids: set, cache: dict, now: datetime, user_agent: str, fetch=None) -> dict:
    """The lead story is the top of the last-hour board, or of today's board when the hour is quiet."""
    period, rows = ("hour", lb["hour"]) if lb["hour"] else ("day", lb["day"])
    if not rows:
        return {}
    row = rows[0]
    cluster = next((c for c in clusters if c["id"] == row["id"]), None)
    media = find_media(cluster, direct_ids, cache, now, user_agent, fetch) if cluster else {"img": "", "credit": "", "desc": ""}
    return {
        "id": row["id"],
        "title": row["title"],
        "lang": row["lang"],
        "url": row["url"],
        "n": row["n"],
        "period": period,
        "latest": row["latest"],
        **media,
    }


def prune_cache(cache: dict, now: datetime) -> dict:
    cutoff = now - timedelta(days=KEEP_DAYS)
    kept = {u: m for u, m in cache.items() if datetime.fromisoformat(m["t"]) >= cutoff}
    if len(kept) > MAX_META:
        newest = sorted(kept.items(), key=lambda kv: kv[1]["t"], reverse=True)[:MAX_META]
        kept = dict(newest)
    return kept
