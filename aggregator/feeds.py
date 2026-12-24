"""Download and parse RSS, Atom and Google News sitemap files. Standard library only."""
import gzip
import json
import time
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


def parse_feed(data: bytes, naive_tz: timezone) -> list:
    """Return [{'title','link','pub'}] from RSS, Atom or a news sitemap."""
    root = ET.fromstring(data)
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
            out.append({"title": title, "link": loc, "pub": parse_date(pub, naive_tz)})
        return out
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        title = link = pub = guid = ""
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
        if not link and guid.startswith("http"):
            link = guid
        out.append({"title": title, "link": link, "pub": parse_date(pub, naive_tz)})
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
            except Exception:
                time.sleep(2)
                data = download(feed["url"], cfg["user_agent"])
        rows = parse_feed(data, naive_tz)
        for row in rows[: cfg["max_items_per_feed"]]:
            title = clean_title(row["title"])
            link = canon_url(row["link"])
            if len(title) < 10 or not link:
                continue
            pub = row["pub"] or now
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
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda f: _load_one(f, cfg, fixtures, now, naive_tz), active))
    arts = [a for chunk, _ in results for a in chunk]
    health = [h for _, h in results]
    return arts, health


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
