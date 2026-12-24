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


_IMG_EXT = re.compile(r"\.(jpe?g|png|webp|gif|avif)(\?|$)", re.I)
_IMG_TAG = re.compile(r"<img\b[^>]*?\bsrc=[\"']([^\"']+)[\"']", re.I)
_BAD_IMG = re.compile(r"logo|placeholder|default[-_]?(image|og|thumb)|favicon|sprite|blank\.", re.I)
DESC_MAX = 220


def clean_img(url: str) -> str:
    """Keep only an http(s) picture address. Anything else is dropped."""
    url = html.unescape((url or "").strip())
    if url.startswith("//"):
        url = "https:" + url
    if not url.startswith(("http://", "https://")) or len(url) > 500 or _BAD_IMG.search(url):
        return ""
    return url


def clean_desc(raw: str, title: str = "") -> str:
    """Turn an RSS description into one plain, short line. Returns '' if it adds nothing to the headline."""
    s = raw or ""
    if "&lt;" in s or "&amp;" in s:
        s = html.unescape(s)
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.split(r"\bThe post\b.*?\bappeared first on\b", s)[0].strip()
    s = re.sub(r"\s*(Read more|আরও পড়ুন|বিস্তারিত)[\s.…»>-]*$", "", s, flags=re.I).strip()
    if len(s) < 25:
        return ""
    t = re.sub(r"\W+", "", title.lower())
    if t and re.sub(r"\W+", "", s.lower()).startswith(t) and len(s) < len(title) + 25:
        return ""  # the description only repeats the headline
    if len(s) > DESC_MAX:
        cut = s[:DESC_MAX].rsplit(" ", 1)[0].rstrip(" ,;:-–—")
        s = cut + "…"
    return s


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
        m = re.search(r"<(?:media:content|media:thumbnail|enclosure)\b[^>]*?\burl=[\"']([^\"']+)[\"']", block, re.I)
        raw_desc = _tag(block, "description") or _tag(block, "content:encoded")
        img = m.group(1) if m else ((_IMG_TAG.search(raw_desc) or [None, ""])[1] if raw_desc else "")
        out.append({"title": _tag(block, "title"), "link": link, "pub": parse_date(pub, naive_tz),
                    "source": _tag(block, "source"), "img": img, "desc": raw_desc})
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
            loc = title = pub = img = ""
            for el in url:
                if _local(el.tag) == "image" and not img:
                    img = next((_text(x) for x in el if _local(x.tag) == "loc"), "")
            for el in url.iter():
                n = _local(el.tag)
                if n == "loc" and not loc:
                    loc = _text(el)
                elif n == "title" and not title:
                    title = _text(el)
                elif n == "publication_date" and not pub:
                    pub = _text(el)
            out.append({"title": title, "link": loc, "pub": parse_date(pub, naive_tz), "source": "", "img": img, "desc": ""})
        return out
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        title = link = pub = guid = source = img = raw_desc = raw_enc = ""
        for d in el.iter():
            if img:
                break
            dn = _local(d.tag)
            u = (d.get("url") or "").strip()
            if dn in ("content", "thumbnail", "enclosure") and u:
                typ, med = (d.get("type") or "").lower(), (d.get("medium") or "").lower()
                if dn == "thumbnail" or typ.startswith("image/") or med == "image" or _IMG_EXT.search(u):
                    img = u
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
            elif n in ("description", "summary") and not raw_desc:
                raw_desc = "".join(ch.itertext())
            elif n == "encoded" and not raw_enc:
                raw_enc = "".join(ch.itertext())
        if not link and guid.startswith("http"):
            link = guid
        text = raw_desc or raw_enc
        if not img and text:
            m = _IMG_TAG.search(text) or _IMG_TAG.search(html.unescape(text))
            img = m.group(1) if m else ""
        out.append({"title": title, "link": link, "pub": parse_date(pub, naive_tz), "source": source,
                    "img": img, "desc": text})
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


# Pages that are not news headlines: e-paper issues, section pages, bulletins named by date.
_EPAPER = re.compile(r"ই-?পেপার|e-?paper", re.I)
_PAGE_NO = re.compile(r"(পাতা|\bpage)\s*[০-৯0-9]", re.I)
_DATE_IN_TITLE = re.compile(
    r"(জানুয়ারি|ফেব্রুয়ারি|মার্চ|এপ্রিল|মে|জুন|জুলাই|আগস্ট|সেপ্টেম্বর|অক্টোবর|নভেম্বর|ডিসেম্বর)[\s,]*[০-৯0-9]{4}"
    r"|[০-৯0-9]{1,2}\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s,]*20\d\d",
    re.I,
)
NO_RETRY = (401, 403, 404, 410, 429)


def is_junk_title(title: str, outlet_name: str = "") -> bool:
    """True for titles that are page names, not headlines."""
    if _EPAPER.search(title) or _PAGE_NO.search(title) or _DATE_IN_TITLE.search(title):
        return True
    if title.count(" / ") >= 2 or " // " in title or title.startswith(("Video Gallery", "সর্বশেষ খবর /")):
        return True
    if outlet_name and (title.startswith(outlet_name + " - ") or title.startswith(outlet_name + " / ")):
        return True
    return False


def pick_due(feeds: list, now: datetime, per_run: int, slot_minutes: int = 30) -> tuple:
    """Choose which Google News feeds to read this run. The start point moves every slot so each outlet gets its turn."""
    n = len(feeds)
    if per_run <= 0 or n <= per_run:
        return list(feeds), []
    start = (int(now.timestamp() // (slot_minutes * 60)) * per_run) % n
    idx = [(start + i) % n for i in range(per_run)]
    chosen = [feeds[i] for i in idx]
    later = [f for i, f in enumerate(feeds) if i not in set(idx)]
    return chosen, later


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
            if len(title) < 10 or not link or is_junk_title(title, feed.get("name", "")):
                continue
            pub = row["pub"] + shift if row["pub"] else now
            if pub > now + timedelta(hours=1):
                pub = now
            art = {
                "url": link,
                "title": title,
                "outlet": feed["id"],
                "lang": feed.get("lang") or guess_lang(title),
                "pub": pub.isoformat(),
                "seen": now.isoformat(),
            }
            if not feed.get("gnews"):  # Google News rows carry no photo and no real summary
                img = clean_img(row.get("img", ""))
                desc = clean_desc(row.get("desc", ""), title)
                if img:
                    art["img"] = img
                if desc:
                    art["desc"] = desc
            arts.append(art)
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
    # Google News feeds: only some each run (the start point rotates), one at a time, with a pause.
    # If Google says "too many requests", wait once and retry, then stop for this run.
    per_run = 0 if fixtures else int(cfg.get("google_per_run", 27))
    due, later = pick_due(via_google, now, per_run, int(cfg.get("google_slot_minutes", 30)))
    delay = float(cfg.get("google_delay_seconds", 3.0))
    limited = False
    for f in due:
        if limited:
            results.append(([], {"id": f["id"], "name": f["name"], "url": f["url"], "ok": False, "items": 0,
                                 "error": "skipped: Google News asked us to slow down", "ms": 0}))
            continue
        res = _load_one(f, cfg, fixtures, now, naive_tz)
        if "429" in res[1]["error"] and not fixtures:
            time.sleep(25)
            res = _load_one(f, cfg, fixtures, now, naive_tz)
        results.append(res)
        if "429" in res[1]["error"] or "503" in res[1]["error"]:
            limited = True
        if not fixtures:
            time.sleep(delay)
    for f in later:
        results.append(([], {"id": f["id"], "name": f["name"], "url": f["url"], "ok": False, "later": True,
                             "items": 0, "error": "", "ms": 0}))
    arts = [a for chunk, _ in results for a in chunk]
    health = [h for _, h in results]
    return arts, health


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
