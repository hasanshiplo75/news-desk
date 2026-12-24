"""Download and parse RSS, Atom and Google News sitemap files. Standard library only."""
import gzip
import html
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from .text import canon_url, clean_title, guess_lang

MAX_BYTES = 5 * 1024 * 1024


def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _text(el) -> str:
    return (el.text or "").strip() if el is not None else ""


def parse_date(raw: str, naive_tz: timezone):
    """Return an aware UTC datetime, or None."""
    raw = (raw or "").strip()
    if not raw:
        return None
    dt = None
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        pass
    if dt is None:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=naive_tz)
    return dt.astimezone(timezone.utc)


_ITEM_RE = re.compile(r"<item\b[^>]*>(.*?)</item>", re.S | re.I)
_CDATA_RE = re.compile(r"^<!\[CDATA\[(.*?)\]\]>$", re.S)


def _tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", block, re.S | re.I)
    if not m:
        return ""
    v = m.group(1).strip()
    cd = _CDATA_RE.match(v)
    return cd.group(1).strip() if cd else html.unescape(v)


def _parse_loose(data: bytes, naive_tz: timezone) -> list:
    """Last resort for sloppy RSS that a strict XML parser rejects (bare & signs, junk before the header)."""
    text = data.decode("utf-8", "ignore")
    out = []
    for m in _ITEM_RE.finditer(text):
        block = m.group(1)
        link = _tag(block, "link") or (_tag(block, "guid") if _tag(block, "guid").startswith("http") else "")
        pub = _tag(block, "pubDate") or _tag(block, "dc:date") or _tag(block, "published")
        out.append({"title": _tag(block, "title"), "link": link, "pub": parse_date(pub, naive_tz), "source": _tag(block, "source")})
    return out


def parse_feed(data: bytes, naive_tz: timezone) -> list:
    """Return [{'title','link','pub','source'}] from RSS, Atom or a news sitemap."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        rows = _parse_loose(data, naive_tz)
        if rows:
            return rows
        raise
    kind = _local(root.tag)
    out = []
    if kind == "urlset":
        for url in root:
            if _local(url.tag) != "url":
                continue
            loc = title = pub = ""
            for el in url.iter():
                n = _local(el.tag)
                if n == "loc" and not loc:
                    loc = _text(el)
                elif n == "title" and not title:
                    title = _text(el)
                elif n == "publication_date" and not pub:
                    pub = _text(el)
            out.append({"title": title, "link": loc, "pub": parse_date(pub, naive_tz), "source": ""})
        return out
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        title = link = pub = guid = source = ""
        for ch in el:
            n = _local(ch.tag)
            if n == "title" and not title:
                title = "".join(ch.itertext()).strip()
            elif n == "link":
                href = ch.get("href")
                if href:
                    if ch.get("rel") in (None, "alternate") and not link:
                        link = href.strip()
                elif not link:
                    link = _text(ch)
            elif n == "guid" and not guid:
                guid = _text(ch)
            elif n in ("pubdate", "published", "updated", "date") and not pub:
                pub = _text(ch)
            elif n == "source" and not source:
                source = _text(ch)
        if not link and guid.startswith("http"):
            link = guid
        out.append({"title": title, "link": link, "pub": parse_date(pub, naive_tz), "source": source})
    return out


def download(url: str, user_agent: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.5",
            "Accept-Encoding": "gzip",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(MAX_BYTES + 1)
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.GzipFile(fileobj=__import__("io").BytesIO(raw)).read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("feed larger than 5 MB")
    return raw


# Daily e-paper index pages are not news headlines.
_EPAPER = re.compile(r"ই-?পেপার|e-?paper", re.I)
NO_RETRY = (401, 403, 404, 410, 429)


def strip_source(title: str, source: str = "") -> str:
    """Google News adds ' - Outlet name' to every headline. Remove it."""
    if source and title.endswith(" - " + source):
        return title[: -(len(source) + 3)].rstrip()
    head, sep, tail = title.rpartition(" - ")
    if sep and head and len(tail) <= 40:
        return head.rstrip()
    return title


def _load_one(feed: dict, cfg: dict, fixtures, now: datetime, naive_tz: timezone):
    started = time.time()
    health = {"id": feed["id"], "name": feed["name"], "url": feed["url"], "ok": False, "items": 0, "error": ""}
    arts = []
    try:
        if fixtures:
            data = (Path(fixtures) / f"{feed['id']}.xml").read_bytes()
        else:
            try:
                data = download(feed["url"], cfg["user_agent"])
            except urllib.error.HTTPError as exc:
                if exc.code in NO_RETRY:
                    raise  # a firewall or a wrong address will not change in two seconds
                time.sleep(2)
                data = download(feed["url"], cfg["user_agent"])
            except Exception:
                time.sleep(2)
                data = download(feed["url"], cfg["user_agent"])
        rows = parse_feed(data, naive_tz)
        shift = timedelta(hours=float(feed.get("shift_hours", 0)))
        for row in rows[: cfg["max_items_per_feed"]]:
            title = clean_title(row["title"])
            if feed.get("gnews"):
                title = strip_source(title, clean_title(row.get("source", "")))
            link = canon_url(row["link"])
            if len(title) < 10 or not link or _EPAPER.search(title):
                continue
            pub = row["pub"] + shift if row["pub"] else now
            if pub > now + timedelta(hours=1):
                pub = now
            arts.append(
                {
                    "url": link,
                    "title": title,
                    "outlet": feed["id"],
                    "lang": feed.get("lang") or guess_lang(title),
                    "pub": pub.isoformat(),
                    "seen": now.isoformat(),
                }
            )
        health["ok"] = True
        health["items"] = len(arts)
    except Exception as exc:  # one bad feed must never stop the build
        health["error"] = f"{type(exc).__name__}: {exc}"[:200]
    health["ms"] = int((time.time() - started) * 1000)
    return arts, health


def fetch_all(feeds: list, cfg: dict, now: datetime, fixtures=None):
    naive_tz = timezone(timedelta(hours=cfg["utc_offset_hours"]))
    active = [f for f in feeds if f.get("enabled", True)]
    direct = [f for f in active if not f.get("gnews")]
    via_google = [f for f in active if f.get("gnews")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda f: _load_one(f, cfg, fixtures, now, naive_tz), direct))
    # Google News feeds go one at a time with a pause, and stop if Google asks us to slow down.
    limited = False
    for f in via_google:
        if limited:
            results.append(([], {"id": f["id"], "name": f["name"], "url": f["url"], "ok": False, "items": 0,
                                 "error": "skipped: Google News asked us to slow down", "ms": 0}))
            continue
        res = _load_one(f, cfg, fixtures, now, naive_tz)
        results.append(res)
        if "429" in res[1]["error"] or "503" in res[1]["error"]:
            limited = True
        if not fixtures:
            time.sleep(1.0)
    arts = [a for chunk, _ in results for a in chunk]
    health = [h for _, h in results]
    return arts, health


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
