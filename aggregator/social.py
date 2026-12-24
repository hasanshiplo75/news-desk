"""Picture cards and Facebook posts for the biggest stories. No AI.

How it works
1. Each build calls `choose` (which stories deserve a post?) and `make_cards` (one picture card each).
   A card holds the publisher's photo with credit, the headline, and how many outlets reported the story.
   When no usable photo is found the card is text only.
2. The build writes the cards and a queue file (queue.json) to a folder that is NOT part of the website.
3. A later workflow step runs `python -m aggregator.social post`. It posts the cards to a Facebook Page
   with the Graph API. Nothing is posted unless FB_PAGE_ID and FB_PAGE_TOKEN are set. Without them the step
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
MAX_IMG = 6_000_000
MIN_WIDTH = 480  # a smaller photo looks blurry on a card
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


def fetch_image(url: str, user_agent: str, timeout: int = 15):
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
    return check_photo(data)


def check_photo(data: bytes):
    if not data or len(data) > MAX_IMG:
        return None
    info = image_info(data)
    if not info:
        return None
    kind, w, _ = info
    if (w and w < MIN_WIDTH) or (not w and len(data) < 20_000):
        return None
    return data, kind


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
    """(stories to post, reason when none). Biggest first, at most `social_max_per_run`."""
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
    n = int(cfg.get("social_max_per_run", 1))
    return out[:n], ("" if out else "no story reported by enough outlets that has not been posted")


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


CARD_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:%(w)dpx;height:%(h)dpx;overflow:hidden}
body{font-family:'BB','Noto Sans Bengali','Noto Sans',sans-serif;font-weight:500;color:#14181f;background:#fff}
.card{width:%(w)dpx;height:%(h)dpx;display:flex;flex-direction:column;position:relative}
.ph{height:650px;position:relative;overflow:hidden;background:#0b6b4f;flex:none}
.ph img{width:100%%;height:100%%;object-fit:cover;display:block}
.ph .shade{position:absolute;left:0;right:0;bottom:0;height:200px;background:linear-gradient(to top,rgba(0,0,0,.6),rgba(0,0,0,0))}
.cat{position:absolute;left:48px;top:44px;background:#d9480f;color:#fff;font-weight:700;font-size:38px;line-height:1;padding:14px 28px 16px;border-radius:999px}
.credit{position:absolute;right:36px;bottom:28px;background:rgba(0,0,0,.62);color:#fff;font-size:28px;line-height:1;padding:11px 20px 13px;border-radius:10px}
.pn{flex:1;padding:42px 56px 30px;display:flex;flex-direction:column;border-top:10px solid #0b6b4f}
h1{font-weight:700;line-height:1.32;color:#14181f;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:5;overflow:hidden}
.row{margin-top:auto;display:flex;align-items:center;gap:22px}
.num{min-width:104px;height:104px;padding:0 16px;border-radius:24px;background:#0b6b4f;color:#fff;font-weight:700;font-size:62px;display:grid;place-items:center;line-height:1}
.lbl{font-size:36px;line-height:1.3;color:#14181f;font-weight:700}
.date{margin-left:auto;font-size:28px;color:#5d6675;text-align:right;line-height:1.3}
.ft{height:100px;background:#0b6b4f;color:#fff;display:flex;align-items:center;justify-content:space-between;padding:0 56px;flex:none}
.ft b{font-size:44px;font-weight:700;letter-spacing:-.01em}
.ft span{font-size:28px;opacity:.9;font-weight:500}
.nophoto{background:linear-gradient(160deg,#0b6b4f 0%%,#064534 100%%)}
.nophoto .body{flex:1;padding:80px 64px 30px;display:flex;flex-direction:column}
.nophoto .cat{position:static;align-self:flex-start;margin-bottom:44px}
.nophoto h1{color:#fff;-webkit-line-clamp:8;margin:auto 0}
.nophoto .row{margin-top:auto;padding-bottom:36px}
.nophoto .num{background:#fff;color:#0b6b4f}
.nophoto .lbl{color:#fff}
.nophoto .date{color:rgba(255,255,255,.8)}
.nophoto .ft{background:rgba(0,0,0,.25)}
""" % {"w": W, "h": H}


def headline_size(text: str, photo: bool) -> int:
    n = len(text)
    sizes = (80, 70, 62, 52) if photo else (96, 84, 72, 62)
    return sizes[0] if n <= 55 else sizes[1] if n <= 85 else sizes[2] if n <= 120 else sizes[3]


def card_html(title: str, n: int, category: str, credit: str, date_label: str, site: str,
              photo: tuple = None, ui: str = "bn", brand: str = "Beyond Bangla") -> str:
    """The card as one self-contained page: fonts and photo are embedded."""
    e = html.escape
    num = str(n).translate(ASCII_TO_BN) if ui == "bn" else str(n)
    label = "টি সংবাদমাধ্যম<br>এই খবর প্রকাশ করেছে" if ui == "bn" else "outlets<br>reported this story"
    cat = f'<span class="cat">{e(category)}</span>' if category else ""
    size = headline_size(title, bool(photo))
    row = f'<div class="row"><div class="num">{e(num)}</div><div class="lbl">{label}</div><div class="date">{e(date_label)}</div></div>'
    foot = f'<div class="ft"><b>{e(brand)}</b><span>{e(site)}</span></div>'
    h1 = f'<h1 style="font-size:{size}px">{e(title)}</h1>'
    if photo:
        data, kind = photo
        src = f"data:{MIME[kind]};base64,{base64.b64encode(data).decode()}"
        word = "ছবি" if ui == "bn" else "Photo"
        cred = f'<span class="credit">{word}: {e(credit)}</span>' if credit else ""
        body = (
            f'<div class="ph"><img src="{src}" alt=""><div class="shade"></div>{cat}{cred}</div>'
            f'<div class="pn">{h1}{row}</div>{foot}'
        )
        cls = "card"
    else:
        body = f'<div class="body">{cat}{h1}{row}</div>{foot}'
        cls = "card nophoto"
    return (
        f'<!doctype html><html lang="{ui}"><head><meta charset="utf-8"><style>{_font_css()}{CARD_CSS}</style></head>'
        f'<body><div class="{cls}">{body}</div></body></html>'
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


def caption(c: dict, credit_name: str, story_url: str, ui: str) -> str:
    n = c["n_outlets"]
    if c["lang"] == "bn":
        num = str(n).translate(ASCII_TO_BN)
        lines = [c["title"], "", f"{num}টি সংবাদমাধ্যম এই খবর প্রকাশ করেছে। সব পত্রিকার লিংক:", story_url]
        if credit_name:
            lines += ["", f"ছবি: {credit_name}"]
    else:
        lines = [c["title"], "", f"Reported by {n} outlets. Links to every report:", story_url]
        if credit_name:
            lines += ["", f"Photo: {credit_name}"]
    return "\n".join(lines)


def make_cards(chosen: list, ctx, lexicon, direct_ids: set, meta: dict, now: datetime, cfg: dict,
               out_dir: Path, fetch_meta=None, get_image=None, render=None) -> list:
    """Make one card per chosen story. Returns the queue entries (also written to out_dir/queue.json).

    `get_image(url, user_agent)` and `render(page, path)` can be replaced in tests. When `render` is None
    no card file is made, only the queue entry (this is the offline test mode)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.png"):
        old.unlink()
    ua = cfg["user_agent"]
    budget = {"left": int(cfg.get("social_page_fetch", 6))}
    tries = int(cfg.get("social_photo_tries", 3))
    queue = []
    for c in chosen:
        photo, credit = None, ""
        if get_image is not None:
            n = 0
            for url, outlet in photo_candidates(c, direct_ids, meta, now, ua, fetch_meta, budget):
                if n >= tries:
                    break
                n += 1
                try:
                    got = get_image(url, ua)
                except Exception:
                    got = None
                if got:
                    photo, credit = got, ctx.outlet_name(outlet)
                    break
        local = datetime.fromisoformat(c["latest"]).astimezone(ctx.tz)
        date_label = f"{ctx.n(local.day)} {ctx.t['months'][local.month - 1]} {ctx.n(local.year)}"
        story_url = f"{ctx.site_url}/story/{c['id']}.html"
        page = card_html(
            c["title"], c["n_outlets"], lexicon.category_name(c.get("cat", "national"), ctx.ui), credit,
            date_label, ctx.site_url.replace("https://", "").replace("http://", ""), photo, c["lang"],
            cfg.get("site_name", "Beyond Bangla"),
        )
        name = f"{c['id']}.png"
        if render is not None:
            try:
                render(page, out_dir / name)
            except Exception as exc:  # a card that cannot be drawn is skipped, the site is not affected
                print(f"Card for {c['id']} failed: {exc}", file=sys.stderr)
                continue
        queue.append({
            "id": c["id"], "title": c["title"], "n": c["n_outlets"], "lang": c["lang"],
            "card": name if render is not None else "", "photo_credit": credit if photo else "",
            "caption": caption(c, credit if photo else "", story_url, ctx.ui),
            "urls": [a["url"] for a in c["articles"]], "story_url": story_url,
        })
    (out_dir / "queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=1), encoding="utf-8")
    return queue


# ---------------------------------------------------------------- posting


class FBError(Exception):
    def __init__(self, status: int, message: str, code=None):
        super().__init__(message)
        self.status, self.code = status, code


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
    req = urllib.request.Request(
        f"https://graph.facebook.com/{version}/{page_id}/photos",
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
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


def post_queue(queue_dir: Path, data_dir: Path, now: datetime, cfg: dict, env: dict, poster=post_photo) -> dict:
    """Post what the build queued. Returns a summary dict. Never raises for a Facebook problem."""
    queue_dir = Path(queue_dir)
    try:
        queue = json.loads((queue_dir / "queue.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        queue = []
    state = read_state(data_dir)
    tz = timezone(timedelta(hours=cfg.get("utc_offset_hours", 6)))
    page_id, token = env.get("FB_PAGE_ID", "").strip(), env.get("FB_PAGE_TOKEN", "").strip()
    out = {"queued": len(queue), "posted": [], "mode": "live" if (page_id and token) else "dry run", "note": ""}
    if not queue:
        out["note"] = "nothing queued"
        return out
    why = may_post_now(state, now, cfg, tz)
    if why:
        out["note"] = why
        return out
    for q in queue:
        if not (page_id and token):
            out["note"] = "FB_PAGE_ID or FB_PAGE_TOKEN is not set, so nothing was posted"
            continue
        if not q.get("card") or not (queue_dir / q["card"]).exists():
            out["note"] = f"card for {q['id']} is missing"
            continue
        try:
            res = poster(page_id, token, (queue_dir / q["card"]).read_bytes(), q["caption"], cfg.get("fb_graph_version", "v25.0"))
        except FBError as exc:
            hint = " (the token is expired or wrong: make a new one)" if exc.code == 190 else ""
            out["note"] = f"Facebook refused: {exc}{hint}"
            break
        state["posted"].append({"id": q["id"], "t": now.isoformat(), "urls": q["urls"], "fb": res.get("post_id") or res.get("id", "")})
        out["posted"].append({"id": q["id"], "title": q["title"], "fb": res.get("post_id") or res.get("id", "")})
        break  # one post per run is the rule; the gap check decides when the next one may go
    if out["posted"]:
        write_state(data_dir, state, now)
    return out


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
    if res["note"].startswith("Facebook refused"):
        print(f"::warning::{res['note']}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"posted={'true' if res['posted'] else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
