"""Picture cards and Facebook posts for the biggest stories. No AI.

How it works
1. Each build calls `choose` (which stories deserve a post?) and `make_cards` (one picture card each).
   A card holds the publisher's photo with credit, the headline, the date, and the site name with its logo.
   A story without a sharp, usable photo is skipped: nothing is ever posted without a real photo.
2. The build writes the cards and a queue file (queue.json) to a folder that is NOT part of the website.
3. A later workflow step runs `python -m aggregator.social post`. It posts the card to a Facebook Page
   with the Graph API. The caption is the headline only. The link to the story page on this site goes in the
   first comment. Nothing is posted unless FB_PAGE_ID and FB_PAGE_TOKEN are set. Without them the step
   is a dry run: it only says what it would post.

Limits (all in config.json): a minimum number of outlets, a maximum age, a gap between posts, a daily cap.
A story that was posted once is never posted again, even if more outlets join it later.
"""
import argparse
import base64
import html
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import lead
from .text import ASCII_TO_BN

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "social" / "fonts"
W, H = 1080, 1350  # 4:5, the tallest shape Facebook shows in full in the feed
PHOTO_H = 760  # the photo fills the top of the card, W x PHOTO_H
MAX_IMG = 6_000_000
MAX_UPSCALE = 1.4  # a photo that must be enlarged more than this to fill its space looks blurry
GENERIC_IMG = re.compile(r"logo|placeholder|no[-_]?image|noimage|favicon|avatar|dummy|sprite|default[-_](image|img|thumb|photo)", re.I)
KEEP_POSTED_DAYS = 14

# Stories with these words are never posted: sexual violence, suicide, and gruesome pictures.
DEFAULT_SKIP_WORDS = ["ধর্ষণ", "ধর্ষিত", "গণধর্ষণ", "আত্মহত্যা", "আত্মহননের", "লাশ", "বীভৎস", "suicide", "rape"]


# ---------------------------------------------------------------- photos


def image_info(data: bytes):
    """(kind, width, height) for a JPEG, PNG or WebP, or None when the bytes are none of these.
    Width and height are 0 when the file type is right but the size cannot be read."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return "png", int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            m = data[i + 1]
            if m == 0xFF:
                i += 1
                continue
            if m == 0xD8 or m == 0x01 or 0xD0 <= m <= 0xD7:
                i += 2
                continue
            if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                return "jpeg", int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
            i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
        return "jpeg", 0, 0
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            return "webp", 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if chunk == b"VP8 " and len(data) >= 30:
            return "webp", int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
        if chunk == b"VP8L" and len(data) >= 25:
            bits = int.from_bytes(data[21:25], "little")
            return "webp", (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        return "webp", 0, 0
    return None


MIME = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def fetch_image(url: str, user_agent: str, timeout: int = 15, max_upscale: float = MAX_UPSCALE):
    """Download one photo for a card. Returns (bytes, kind) or None.
    It reads robots.txt first and gives up quietly on anything odd."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not host or host == "localhost":
        return None
    try:
        ipaddress.ip_address(host)
        return None  # no raw addresses
    except ValueError:
        pass
    if not lead.allowed_by_robots(url, user_agent):
        return None
    req = urllib.request.Request(
        url, headers={"User-Agent": user_agent, "Accept": "image/jpeg,image/png,image/webp;q=0.9,*/*;q=0.1"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(MAX_IMG + 1)
    return check_photo(data, max_upscale)


def check_photo(data: bytes, max_upscale: float = MAX_UPSCALE):
    """(bytes, kind) when the photo is sharp enough to fill the card's photo area, else None."""
    if not data or len(data) > MAX_IMG:
        return None
    info = image_info(data)
    if not info:
        return None
    kind, w, h = info
    if w and h:
        if max(W / w, PHOTO_H / h) > max_upscale:
            return None  # too small: it would have to be enlarged and would look blurry
    elif len(data) < 60_000:
        return None  # size unknown and the file is small
    return data, kind


def generic_images(meta: dict) -> set:
    """Photo addresses that many different story pages share. They are the outlet's logo or a stand-in picture."""
    counts = {}
    for m in meta.values():
        if m.get("img"):
            counts[m["img"]] = counts.get(m["img"], 0) + 1
    return {u for u, n in counts.items() if n >= 3}


def photo_candidates(cluster: dict, direct_ids: set, meta: dict, now: datetime, user_agent: str,
                     fetch=None, budget: dict = None):
    """Yield (photo url, outlet id) for one story: feed photos first, then photos read from story pages.
    Reading a story page costs one unit of `budget`. Results are kept in `meta`, the same cache the lead uses."""
    arts = sorted(cluster["articles"], key=lambda a: a["pub"], reverse=True)
    seen = set()
    for a in arts:
        if a.get("img") and a["img"] not in seen:
            seen.add(a["img"])
            yield a["img"], a["outlet"]
    for a in arts:
        got = meta.get(a["url"])
        if got and got.get("img") and got["img"] not in seen:
            seen.add(got["img"])
            yield got["img"], a["outlet"]
    if fetch is None or budget is None:
        return
    asked = set()
    for a in arts:
        if budget["left"] <= 0:
            break
        if a["outlet"] not in direct_ids or a["outlet"] in asked:
            continue
        asked.add(a["outlet"])
        got = meta.get(a["url"])
        if got is not None and (got.get("img") or datetime.fromisoformat(got["t"]) > now - timedelta(hours=lead.NEGATIVE_HOURS)):
            continue  # its photo was already offered above, or we asked recently and found nothing
        budget["left"] -= 1
        try:
            got = dict(fetch(a["url"], user_agent))
        except Exception:
            continue
        got["t"] = now.isoformat()
        meta[a["url"]] = got
        if got.get("img") and got["img"] not in seen:
            seen.add(got["img"])
            yield got["img"], a["outlet"]


# ---------------------------------------------------------------- choosing


def read_state(data_dir: Path) -> dict:
    try:
        obj = json.loads((Path(data_dir) / "social.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        obj = {}
    obj.setdefault("posted", [])
    return obj


def write_state(data_dir: Path, state: dict, now: datetime) -> None:
    cutoff = now - timedelta(days=KEEP_POSTED_DAYS)
    state["posted"] = [p for p in state["posted"] if datetime.fromisoformat(p["t"]) >= cutoff]
    path = Path(data_dir) / "social.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def may_post_now(state: dict, now: datetime, cfg: dict, tz) -> str:
    """Empty string when a post is allowed now, otherwise the reason it is not."""
    posted = state.get("posted", [])
    if posted:
        last = max(datetime.fromisoformat(p["t"]) for p in posted)
        gap = int(cfg.get("social_min_gap_minutes", 50))
        if now - last < timedelta(minutes=gap):
            return f"last post was less than {gap} minutes ago"
    today = now.astimezone(tz).date()
    n_today = sum(1 for p in posted if datetime.fromisoformat(p["t"]).astimezone(tz).date() == today)
    cap = int(cfg.get("social_max_per_day", 10))
    if n_today >= cap:
        return f"already {n_today} posts today (limit {cap})"
    return ""


def choose(clusters: list, now: datetime, cfg: dict, state: dict, tz) -> tuple:
    """(candidate stories, reason when none). Biggest first. `make_cards` keeps the first ones that have a good photo."""
    why = may_post_now(state, now, cfg, tz)
    if why:
        return [], why
    langs = cfg.get("social_langs", ["bn"])
    cats = cfg.get("social_categories") or []
    skip = [w.lower() for w in cfg.get("social_skip_words", DEFAULT_SKIP_WORDS)]
    min_out = int(cfg.get("social_min_outlets", 4))
    fresh = now - timedelta(hours=float(cfg.get("social_max_age_hours", 3)))
    young = now - timedelta(hours=float(cfg.get("social_max_story_hours", 12)))
    done_urls = {u for p in state.get("posted", []) for u in p.get("urls", [])}
    out = []
    for c in clusters:
        if c["lang"] not in langs or c["n_outlets"] < min_out:
            continue
        if datetime.fromisoformat(c["latest"]) < fresh or datetime.fromisoformat(c["first"]) < young:
            continue
        if cats and c.get("cat") not in cats:
            continue
        title = c["title"].lower()
        if any(w in title for w in skip):
            continue
        if any(a["url"] in done_urls for a in c["articles"]):
            continue
        out.append(c)
    out.sort(key=lambda c: (c["n_outlets"], c["latest"]), reverse=True)
    return out[: int(cfg.get("social_candidates", 8))], ("" if out else "no story reported by enough outlets that has not been posted")


# ---------------------------------------------------------------- the card


def _font_css() -> str:
    faces = []
    for sub, rng in (("bengali", "U+0980-09FF,U+200C-200D,U+25CC"), ("latin", "U+0000-00FF,U+2000-206F")):
        for weight in (500, 700):
            p = FONT_DIR / f"noto-sans-bengali-{sub}-{weight}-normal.woff2"
            if p.exists():
                b64 = base64.b64encode(p.read_bytes()).decode()
                faces.append(
                    f"@font-face{{font-family:'BB';font-weight:{weight};unicode-range:{rng};"
                    f"src:url(data:font/woff2;base64,{b64}) format('woff2');}}"
                )
    return "".join(faces)


def logo_svg() -> str:
    """The site's logo (the same picture as the browser tab icon), ready to place in the page."""
    try:
        text = (ROOT / "static" / "favicon.svg").read_text(encoding="utf-8")
    except OSError:
        return ""
    return text[text.index("<svg"):] if "<svg" in text else ""


CARD_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:%(w)dpx;height:%(h)dpx;overflow:hidden}
body{font-family:'BB','Noto Sans Bengali','Noto Sans',sans-serif;font-weight:500;color:#14181f;background:#fff}
.card{width:%(w)dpx;height:%(h)dpx;display:flex;flex-direction:column;position:relative}
.ph{height:%(ph)dpx;position:relative;overflow:hidden;background:#0b6b4f;flex:none}
.ph img{width:100%%;height:100%%;object-fit:cover;object-position:50%% 30%%;display:block}
.ph .shade{position:absolute;left:0;right:0;bottom:0;height:190px;background:linear-gradient(to top,rgba(0,0,0,.6),rgba(0,0,0,0))}
.cat{position:absolute;left:48px;top:44px;background:#d9480f;color:#fff;font-weight:700;font-size:38px;line-height:1;padding:14px 28px 16px;border-radius:999px}
.credit{position:absolute;right:36px;bottom:28px;background:rgba(0,0,0,.62);color:#fff;font-size:28px;line-height:1;padding:11px 20px 13px;border-radius:10px}
.pn{flex:1;padding:38px 56px 26px;display:flex;flex-direction:column;border-top:10px solid #0b6b4f}
h1{font-weight:700;line-height:1.32;text-wrap:balance;color:#14181f;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:5;overflow:hidden}
.date{margin-top:auto;font-size:30px;color:#5d6675;line-height:1.3}
.ft{height:110px;background:#0b1913;color:#fff;display:flex;align-items:center;justify-content:space-between;padding:0 48px;flex:none}
.brand{display:flex;align-items:center;gap:22px}
.logo svg{width:70px;height:70px;display:block}
.ft b{font-size:46px;font-weight:700;letter-spacing:-.01em}
.ft span.url{font-size:28px;opacity:.85;font-weight:500}
""" % {"w": W, "h": H, "ph": PHOTO_H}


def headline_size(text: str) -> int:
    n = len(text)
    return 84 if n <= 45 else 72 if n <= 70 else 62 if n <= 95 else 54 if n <= 130 else 48


def card_html(title: str, category: str, credit: str, date_label: str, site: str, photo: tuple = None,
              ui: str = "bn", brand: str = "Beyond Bangla", photo_url: str = "", font_css: str = None) -> str:
    """The card as one self-contained page: fonts, logo and photo are embedded.
    `photo_url` (instead of `photo`) is only for previews in a browser."""
    e = html.escape
    if photo:
        data, kind = photo
        src = f"data:{MIME[kind]};base64,{base64.b64encode(data).decode()}"
    else:
        src = photo_url
    if not src:
        raise ValueError("a card needs a photo")
    word = "ছবি" if ui == "bn" else "Photo"
    cred = f'<span class="credit">{word}: {e(credit)}</span>' if credit else ""
    cat = f'<span class="cat">{e(category)}</span>' if category else ""
    h1 = f'<h1 style="font-size:{headline_size(title)}px">{e(title)}</h1>'
    foot = f'<div class="ft"><div class="brand"><span class="logo">{logo_svg()}</span><b>{e(brand)}</b></div><span class="url">{e(site)}</span></div>'
    body = (
        f'<div class="ph"><img src="{e(src, quote=True)}" alt=""><div class="shade"></div>{cat}{cred}</div>'
        f'<div class="pn">{h1}<div class="date">{e(date_label)}</div></div>{foot}'
    )
    css = _font_css() if font_css is None else font_css
    return (
        f'<!doctype html><html lang="{ui}"><head><meta charset="utf-8"><style>{css}{CARD_CSS}</style></head>'
        f'<body><div class="card">{body}</div></body></html>'
    )


def find_chrome() -> str:
    for name in (os.environ.get("CHROME_BIN"), "google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if name and shutil.which(name):
            return shutil.which(name)
    return ""


def render_png(page: str, out: Path, chrome: str = "") -> None:
    """Draw the card page into a PNG with headless Chrome."""
    chrome = chrome or find_chrome()
    if not chrome:
        raise RuntimeError("Chrome was not found")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "card.html"
        src.write_text(page, encoding="utf-8")
        shot = Path(tmp) / "card.png"
        subprocess.run(
            [chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
             "--force-device-scale-factor=1", f"--window-size={W},{H}", "--virtual-time-budget=5000",
             f"--user-data-dir={Path(tmp) / 'profile'}", f"--screenshot={shot}", src.as_uri()],
            capture_output=True, timeout=90, check=True,
        )
        data = shot.read_bytes()
    info = image_info(data)
    if not info or (info[1], info[2]) != (W, H):
        raise RuntimeError(f"card has the wrong size: {info}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)


def caption(c: dict) -> str:
    """The post text is the headline and nothing else. The link goes in the first comment."""
    return c["title"]


def make_cards(candidates: list, ctx, lexicon, direct_ids: set, meta: dict, now: datetime, cfg: dict,
               out_dir: Path, fetch_meta=None, get_image=None, render=None) -> tuple:
    """Make cards for the first stories that have a sharp, usable photo.
    Returns (queue entries, number of stories skipped). The queue is also written to out_dir/queue.json.

    A story with no usable photo is skipped, never posted without one. `get_image(url, user_agent)` and
    `render(page, path)` can be replaced in tests. Without `get_image` or `render` (offline test mode)
    nothing is made."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.png"):
        old.unlink()
    ua = cfg["user_agent"]
    budget = {"left": int(cfg.get("social_page_fetch", 12))}
    tries = int(cfg.get("social_photo_tries", 3))
    want = int(cfg.get("social_max_per_run", 1))
    generic = generic_images(meta)
    queue, skipped = [], 0
    for c in candidates:
        if len(queue) >= want:
            break
        if get_image is None or render is None:
            skipped += 1
            continue
        photo, credit, photo_url, n = None, "", "", 0
        for url, outlet in photo_candidates(c, direct_ids, meta, now, ua, fetch_meta, budget):
            if n >= tries:
                break
            if GENERIC_IMG.search(url) or url in generic:
                continue  # a logo or stand-in picture, not a photo of the story
            n += 1
            try:
                got = get_image(url, ua)
            except Exception:
                got = None
            if got:
                photo, credit, photo_url = got, ctx.outlet_name(outlet), url
                break
        if not photo:
            skipped += 1
            continue
        local = datetime.fromisoformat(c["latest"]).astimezone(ctx.tz)
        date_label = f"{ctx.n(local.day)} {ctx.t['months'][local.month - 1]} {ctx.n(local.year)}"
        page = card_html(
            c["title"], lexicon.category_name(c.get("cat", "national"), ctx.ui), credit, date_label,
            ctx.site_url.replace("https://", "").replace("http://", ""), photo, c["lang"], cfg.get("site_name", "Beyond Bangla"),
        )
        name = f"{c['id']}.png"
        try:
            render(page, out_dir / name)
        except Exception as exc:  # a card that cannot be drawn is skipped, the site is not affected
            print(f"Card for {c['id']} failed: {exc}", file=sys.stderr)
            skipped += 1
            continue
        story_url = f"{ctx.site_url}/story/{c['id']}.html"
        queue.append({
            "id": c["id"], "title": c["title"], "n": c["n_outlets"], "lang": c["lang"], "card": name,
            "photo_credit": credit, "photo_url": photo_url, "caption": caption(c), "comment": story_url,
            "urls": [a["url"] for a in c["articles"]], "story_url": story_url,
        })
    (out_dir / "queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=1), encoding="utf-8")
    return queue, skipped


# ---------------------------------------------------------------- posting


class FBError(Exception):
    def __init__(self, status: int, message: str, code=None):
        super().__init__(message)
        self.status, self.code = status, code


def _graph(url: str, body: bytes, headers: dict, token: str, timeout: int) -> dict:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            err = json.loads(exc.read().decode("utf-8")).get("error", {})
        except Exception:
            err = {}
        msg = str(err.get("message") or f"HTTP {exc.code}").replace(token, "***")
        raise FBError(exc.code, msg, err.get("code")) from None
    except urllib.error.URLError as exc:
        raise FBError(0, f"network problem: {exc.reason}") from None


def post_photo(page_id: str, token: str, png: bytes, text: str, version: str = "v25.0", timeout: int = 90) -> dict:
    """Post one photo to a Facebook Page. Returns {'id': photo id, 'post_id': post id}."""
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in (("caption", text), ("published", "true"), ("access_token", token)):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="source"; filename="card.png"\r\n'
        "Content-Type: image/png\r\n\r\n".encode("utf-8") + png + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return _graph(
        f"https://graph.facebook.com/{version}/{page_id}/photos", b"".join(parts),
        {"Content-Type": f"multipart/form-data; boundary={boundary}"}, token, timeout,
    )


def post_comment(post_id: str, token: str, text: str, version: str = "v25.0", timeout: int = 60) -> dict:
    """Comment on a post as the Page. Returns {'id': comment id}."""
    body = urllib.parse.urlencode({"message": text, "access_token": token}).encode("utf-8")
    return _graph(
        f"https://graph.facebook.com/{version}/{post_id}/comments", body,
        {"Content-Type": "application/x-www-form-urlencoded"}, token, timeout,
    )


def _hint(exc: "FBError") -> str:
    if exc.code == 190:
        return " (the token is expired or wrong: make a new one)"
    if exc.code in (10, 200, 283):
        return " (the token lacks a permission: check the list in the README)"
    return ""


def post_queue(queue_dir: Path, data_dir: Path, now: datetime, cfg: dict, env: dict,
               poster=post_photo, commenter=post_comment) -> dict:
    """Post what the build queued. Returns a summary dict. Never raises for a Facebook problem."""
    queue_dir = Path(queue_dir)
    try:
        queue = json.loads((queue_dir / "queue.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        queue = []
    state = read_state(data_dir)
    tz = timezone(timedelta(hours=cfg.get("utc_offset_hours", 6)))
    version = cfg.get("fb_graph_version", "v25.0")
    page_id, token = env.get("FB_PAGE_ID", "").strip(), env.get("FB_PAGE_TOKEN", "").strip()
    live = bool(page_id and token)
    out = {"queued": len(queue), "posted": [], "mode": "live" if live else "dry run", "note": ""}
    changed = False

    # A post whose link comment failed earlier gets another try, for up to a day.
    if live:
        for p in state["posted"]:
            if p.get("link_pending") and p.get("fb") and p.get("link") and now - datetime.fromisoformat(p["t"]) < timedelta(hours=24):
                try:
                    commenter(p["fb"], token, p["link"], version)
                    p["link_pending"] = False
                    changed = True
                except FBError as exc:
                    out["note"] = f"Facebook refused the link comment: {exc}{_hint(exc)}"
                    break

    def done():
        if changed:
            write_state(data_dir, state, now)
        return out

    if not queue:
        out["note"] = out["note"] or "nothing queued"
        return done()
    why = may_post_now(state, now, cfg, tz)
    if why:
        out["note"] = out["note"] or why
        return done()
    if not live:
        out["note"] = "FB_PAGE_ID or FB_PAGE_TOKEN is not set, so nothing was posted"
        return done()
    q = queue[0]  # one post per run; the gap check decides when the next one may go
    if not q.get("card") or not (queue_dir / q["card"]).exists():
        out["note"] = f"card for {q['id']} is missing"
        return done()
    try:
        res = poster(page_id, token, (queue_dir / q["card"]).read_bytes(), q["caption"], version)
    except FBError as exc:
        out["note"] = f"Facebook refused: {exc}{_hint(exc)}"
        return done()
    fb = res.get("post_id") or res.get("id", "")
    rec = {"id": q["id"], "t": now.isoformat(), "urls": q["urls"], "fb": fb, "link": q["comment"], "link_pending": False}
    state["posted"].append(rec)
    changed = True
    out["posted"].append({"id": q["id"], "title": q["title"], "fb": fb})
    try:
        commenter(fb, token, q["comment"], version)
    except FBError as exc:
        rec["link_pending"] = True  # tried again on the next run
        out["note"] = f"posted, but the link comment failed: {exc}{_hint(exc)}"
    return done()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m aggregator.social")
    ap.add_argument("command", choices=["post"])
    ap.add_argument("--queue", default=str(ROOT / "social_out"))
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    args = ap.parse_args(argv)
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    res = post_queue(Path(args.queue), Path(args.data), datetime.now(timezone.utc), cfg, os.environ)
    lines = [f"Facebook: {res['mode']}; queued {res['queued']}; posted {len(res['posted'])}" + (f"; {res['note']}" if res["note"] else "")]
    for p in res["posted"]:
        lines.append(f"- posted {p['id']}: {p['title']} (Facebook id {p['fb']})")
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write("\n### Facebook\n\n" + "\n".join(lines) + "\n")
    if "refused" in res["note"] or "failed" in res["note"]:
        print(f"::warning::{res['note']}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"posted={'true' if res['posted'] else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
