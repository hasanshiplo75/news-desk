"""Turn clusters into static HTML, RSS and sitemap files. Everything user-visible is escaped."""
import html
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from urllib.parse import urlsplit

from .text import ASCII_TO_BN, href

UI = {
    "bn": {
        "top": "শীর্ষ খবর",
        "latest": "সর্বশেষ",
        "archive": "আর্কাইভ",
        "about": "সম্পর্কে",
        "all": "সব",
        "lang_label": "ভাষা",
        "lang_bn_title": "শুধু বাংলা শিরোনাম দেখান",
        "lang_en_title": "শুধু ইংরেজি শিরোনাম দেখান",
        "outlets": "টি সংবাদমাধ্যম",
        "updated": "সর্বশেষ হালনাগাদ",
        "today": "আজ",
        "yesterday": "গতকাল",
        "empty": "এখনো কোনো খবর নেই।",
        "reported_by": "যারা প্রকাশ করেছে",
        "disclaimer": "এই সাইটে শিরোনাম, মূল প্রতিবেদনের লিংক এবং প্রকাশকের সংক্ষিপ্ত অংশ (প্রধান খবরে ছবিসহ) দেখানো হয়। প্রতিবেদনের স্বত্ব সংশ্লিষ্ট সংবাদমাধ্যমের।",
        "months": ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"],
        "archive_title": "দিনের শীর্ষ খবরের আর্কাইভ",
        "archive_intro": "প্রতিদিনের সবচেয়ে বেশি সংবাদমাধ্যমে প্রকাশিত খবর।",
        "stories": "টি খবর",
        "about_title": "এই সাইট সম্পর্কে",
        "about_p1": "এই সাইট বিভিন্ন সংবাদমাধ্যমের প্রকাশিত শিরোনাম এক জায়গায় সাজিয়ে দেখায়। একই ঘটনার খবর একসঙ্গে গুচ্ছ করা হয়। যে ঘটনা যত বেশি সংবাদমাধ্যমে এসেছে, সেটি তত ওপরে থাকে।",
        "about_p2": "আমরা প্রতিবেদনের পুরো লেখা কপি করি না। প্রধান খবরে প্রকাশকের নিজস্ব সাইট থেকে একটি ছবি ও সংক্ষিপ্ত অংশ দেখানো হয়, ক্রেডিটসহ। ছবি আমাদের সার্ভারে রাখা হয় না। প্রতিটি শিরোনামে ক্লিক করলে এই সাইটে খবরের আলাদা পাতা খুলবে। সেখানে সংক্ষিপ্ত সারাংশ ও সব সংবাদমাধ্যমের লিংক থাকবে। লিংকে ক্লিক করলে সংবাদমাধ্যমের নিজস্ব পাতা নতুন ট্যাবে খুলবে।",
        "about_p3": "গুচ্ছ করার কাজ স্বয়ংক্রিয়। ভুল হতে পারে। কোনো খবর যাচাই করতে চাইলে মূল প্রতিবেদন পড়ুন।",
        "about_p4": "বিভাগ (জাতীয়, রাজনীতি, অর্থনীতি, আন্তর্জাতিক, খেলাধুলা, বিনোদন) ঠিক হয় শিরোনামের শব্দ দেখে। এটি যন্ত্রের হিসাব, তাই কিছু খবর ভুল বিভাগে পড়তে পারে। \"আলোচনায়\" অংশে একটি নির্দিষ্ট নামের তালিকা থেকে গোনা হয়। কোনো দল বা ব্যক্তির পক্ষে বা বিপক্ষে কিছু বলা হয় না।",
        "about_p5": "আজকের জরিপ অনানুষ্ঠানিক। যে কেউ উত্তর দিতে পারেন, তাই এটি জনমতের বৈজ্ঞানিক নমুনা নয়।",
        "sources": "যেসব সূত্র থেকে শিরোনাম নেওয়া হয়",
        "home": "প্রথম পাতা",
        "not_found": "পাতাটি পাওয়া যায়নি",
        "back": "প্রথম পাতায় ফিরুন",
        "trending": "এখন সবচেয়ে আলোচিত",
        "trending_nav": "আলোচিত",
        "lb_note": "ডানের সংখ্যা দেখায় কতটি সংবাদমাধ্যম খবরটি প্রকাশ করেছে।",
        "lb_hour": "গত {n} ঘণ্টা",
        "lb_minutes": "গত {n} মিনিট",
        "lb_day": "আজ",
        "lb_empty": "এই সময়ে একাধিক সংবাদমাধ্যমে আসা কোনো খবর নেই।",
        "lb_new": "নতুন",
        "lb_more": "আরও",
        "lb_active": "আজ সবচেয়ে বেশি শিরোনাম প্রকাশ করেছে",
        "lb_unit": "টি",
        "lead_hour": "এই ঘণ্টার প্রধান খবর",
        "lead_day": "আজকের প্রধান খবর",
        "lead_count": "{n}টি সংবাদমাধ্যমে প্রকাশিত",
        "photo": "ছবি",
        "more": "আরও দেখুন",
        "less": "কম দেখুন",
        "latest_title": "সর্বশেষ খবর",
        "cats_label": "বিভাগ",
        "people_title": "আলোচনায়",
        "people_sub": "গত ২৪ ঘণ্টায় শিরোনামে সবচেয়ে বেশি এসেছে",
        "people_person": "ব্যক্তি",
        "people_topic": "বিষয়",
        "people_note": "সংখ্যা মানে কতটি শিরোনামে নামটি এসেছে। এটি সমর্থন বা বিরোধিতা বোঝায় না।",
        "people_empty": "এই সময়ে গণনার মতো যথেষ্ট শিরোনাম নেই।",
        "headlines_n": "{n}টি শিরোনাম",
        "stories_n": "{n}টি খবর",
        "topic_intro": "গত ২৪ ঘণ্টায় {h}টি শিরোনামে এসেছে, মোট {s}টি খবরে।",
        "poll_title": "আজকের জরিপ",
        "poll_kind_politics": "রাজনীতি",
        "poll_kind_economy": "অর্থনীতি",
        "poll_kind_international": "আন্তর্জাতিক",
        "poll_kind_custom": "জরিপ",
        "poll_story_label": "খবর",
        "poll_note": "অনানুষ্ঠানিক পাঠক জরিপ। এটি বৈজ্ঞানিক নমুনা নয়।",
        "poll_thanks": "ধন্যবাদ। আপনার উত্তর:",
        "poll_votes": "টি উত্তর",
        "poll_no_total": "মোট ফল এখনো দেখানো হচ্ছে না।",
        "poll_load_failed": "ফল আনা যায়নি। পরে আবার চেষ্টা করুন।",
        "poll_see": "ফল দেখুন",
        "story_summary": "সংক্ষেপে",
        "story_summary_from": "সারাংশের সূত্র",
        "story_no_summary": "{n}টি সংবাদমাধ্যম এই খবর প্রকাশ করেছে। বিস্তারিত পড়তে নিচের যেকোনো লিংকে যান।",
        "story_reports": "সব সংবাদমাধ্যমের প্রতিবেদন",
        "story_total": "মোট {n}টি সংবাদমাধ্যম",
        "story_first": "প্রথম প্রকাশ",
        "story_last": "সর্বশেষ",
        "story_note": "লিংকে ক্লিক করলে সংশ্লিষ্ট সংবাদমাধ্যমের পাতা নতুন ট্যাবে খুলবে।",
        "story_google": "কিছু লিংক গুগল নিউজ হয়ে খোলে। সেটি কয়েক মুহূর্তের মধ্যে সংবাদমাধ্যমের নিজস্ব পাতায় নিয়ে যায়।",
        "story_open": "পড়ুন",
    },
    "en": {
        "top": "Top stories",
        "latest": "Latest",
        "archive": "Archive",
        "about": "About",
        "all": "All",
        "lang_label": "Language",
        "lang_bn_title": "Show Bangla headlines only",
        "lang_en_title": "Show English headlines only",
        "outlets": "outlets",
        "updated": "Last updated",
        "today": "Today",
        "yesterday": "Yesterday",
        "empty": "No stories yet.",
        "reported_by": "Reported by",
        "disclaimer": "This site shows headlines and links, plus a short line from the publisher (and a photo for the lead story). Each report belongs to its publisher.",
        "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        "archive_title": "Daily top stories archive",
        "archive_intro": "Each day's stories covered by the most outlets.",
        "stories": "stories",
        "about_title": "About this site",
        "about_p1": "This site lists headlines from many news outlets in one place. Reports about the same event are grouped together. The more outlets cover an event, the higher it sits.",
        "about_p2": "We do not copy full reports. The lead story shows one photo and a short summary from the publisher's own site, with credit. The photo is not stored on our server. Each headline opens a page on this site with a short summary and a link to every outlet's report. Those links open the outlet's own page in a new tab.",
        "about_p3": "Grouping is automatic and can be wrong. To check a story, read the original report.",
        "about_p4": "Sections (National, Politics, Economy, World, Sports, Entertainment) are chosen by the words in the headline. This is a machine count, so some stories land in the wrong section. The \"In the news\" board counts names from a fixed list. It says nothing for or against any party or person.",
        "about_p5": "Today's poll is informal. Anyone can answer, so it is not a scientific sample of public opinion.",
        "sources": "Sources we read headlines from",
        "home": "Home",
        "not_found": "Page not found",
        "back": "Back to the home page",
        "trending": "Trending now",
        "trending_nav": "Trending",
        "lb_note": "The number on the right is how many outlets reported the story.",
        "lb_hour": "Last {n} h",
        "lb_minutes": "Last {n} min",
        "lb_day": "Today",
        "lb_empty": "No story was reported by more than one outlet in this period.",
        "lb_new": "New",
        "lb_more": "more",
        "lb_active": "Most headlines published today",
        "lb_unit": "",
        "lead_hour": "Lead story this hour",
        "lead_day": "Lead story today",
        "lead_count": "Reported by {n} outlets",
        "photo": "Photo",
        "more": "Show more",
        "less": "Show less",
        "latest_title": "Latest stories",
        "cats_label": "Sections",
        "people_title": "In the news",
        "people_sub": "Named in the most headlines in the last 24 hours",
        "people_person": "People",
        "people_topic": "Topics",
        "people_note": "The number is how many headlines carry the name. It does not mean support or opposition.",
        "people_empty": "Not enough headlines to count in this period.",
        "headlines_n": "{n} headlines",
        "stories_n": "{n} stories",
        "topic_intro": "In {h} headlines over the last 24 hours, across {s} stories.",
        "poll_title": "Today's poll",
        "poll_kind_politics": "Politics",
        "poll_kind_economy": "Economy",
        "poll_kind_international": "World",
        "poll_kind_custom": "Poll",
        "poll_story_label": "Story",
        "poll_note": "Unofficial reader poll. Not a scientific sample.",
        "poll_thanks": "Thank you. Your answer:",
        "poll_votes": " answers",
        "poll_no_total": "Overall results are not shown yet.",
        "poll_load_failed": "Could not load the results. Try again later.",
        "poll_see": "See results",
        "story_summary": "In brief",
        "story_summary_from": "Summary from",
        "story_no_summary": "{n} outlets reported this story. Open any link below to read it.",
        "story_reports": "Reports from every outlet",
        "story_total": "{n} outlets in all",
        "story_first": "First reported",
        "story_last": "Latest",
        "story_note": "Each link opens the outlet's own page in a new tab.",
        "story_google": "Some links go through Google News, which sends you on to the outlet's own page within a moment.",
        "story_open": "Read",
    },
}


class Ctx:
    """Everything the page builders need."""

    def __init__(self, cfg: dict, feeds: list, now: datetime):
        self.cfg = cfg
        self.ui = cfg["ui_lang"] if cfg["ui_lang"] in UI else "bn"
        self.t = UI[self.ui]
        self.now = now
        self.tz = timezone(timedelta(hours=cfg["utc_offset_hours"]))
        self.outlets = {f["id"]: f for f in feeds}
        self.site_url = cfg["site_url"].rstrip("/")

    def n(self, value) -> str:
        s = str(value)
        return s.translate(ASCII_TO_BN) if self.ui == "bn" else s

    def outlet_name(self, oid: str) -> str:
        return self.outlets.get(oid, {}).get("name", oid)

    def when(self, iso: str) -> str:
        dt = datetime.fromisoformat(iso).astimezone(self.tz)
        now = self.now.astimezone(self.tz)
        hm = self.n(dt.strftime("%H:%M"))
        days = (now.date() - dt.date()).days
        if days == 0:
            return f"{self.t['today']} {hm}"
        if days == 1:
            return f"{self.t['yesterday']} {hm}"
        return f"{self.n(dt.day)} {self.t['months'][dt.month - 1]} {hm}"

    def day_label(self, ymd: str) -> str:
        d = datetime.strptime(ymd, "%Y-%m-%d")
        return f"{self.n(d.day)} {self.t['months'][d.month - 1]} {self.n(d.year)}"

    def abs_url(self, path: str) -> str:
        return f"{self.site_url}/{path}" if self.site_url else path


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def lang_switch(ctx: Ctx) -> str:
    """BN / EN chips in the top bar. They only filter headlines by language, and need JavaScript."""
    t = ctx.t
    return (
        f'<div class="langsw" role="group" aria-label="{esc(t["lang_label"])}">'
        f'<button type="button" class="ls-bn" data-f="bn" aria-pressed="false" title="{esc(t["lang_bn_title"])}">BN</button>'
        f'<button type="button" class="ls-en" data-f="en" aria-pressed="false" title="{esc(t["lang_en_title"])}">EN</button>'
        "</div>"
    )


def page(ctx: Ctx, title: str, body: str, root: str = "", desc: str = "", canonical_path: str = "", lang_toggle: bool = False) -> str:
    """Wrap a body in the shared layout. root is the relative path back to the site root."""
    c = ctx.cfg
    t = ctx.t
    full_title = f"{title} | {c['site_name']}" if title else c["site_name"]
    description = desc or c["tagline"]
    canon = f'<link rel="canonical" href="{esc(ctx.abs_url(canonical_path))}">' if ctx.site_url else ""
    og_url = f'<meta property="og:url" content="{esc(ctx.abs_url(canonical_path))}">' if ctx.site_url else ""
    rss = f'<link rel="alternate" type="application/rss+xml" title="{esc(c["site_name"])}" href="{root}rss.xml">'
    return f"""<!doctype html>
<html lang="{ctx.ui}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:site_name" content="{esc(c['site_name'])}">
{og_url}
{canon}
{rss}
<link rel="icon" href="{root}favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+Bengali:wght@400;600;700&display=swap">
<link rel="stylesheet" href="{root}style.css">
<script>document.documentElement.className="js";</script>
</head>
<body>
<header class="top">
  <div class="wrap bar">
    <a class="brand" href="{root or './'}">{esc(c['site_name'])}</a>
    <nav aria-label="main">
      <a href="{root}#trending">{esc(t['trending_nav'])}</a>
      <a href="{root}#people">{esc(t['people_title'])}</a>
      <a href="{root}#top">{esc(t['top'])}</a>
      <a href="{root}#latest">{esc(t['latest'])}</a>
      <a href="{root}archive/">{esc(t['archive'])}</a>
      <a href="{root}about.html">{esc(t['about'])}</a>
    </nav>
    {lang_switch(ctx) if lang_toggle else ""}
  </div>
</header>
<main class="wrap">
{body}
</main>
<footer class="wrap foot">
  <p>{esc(t['disclaimer'])}</p>
  <p>{esc(t['updated'])}: {esc(ctx.when(ctx.now.isoformat()))} · <a href="{root}rss.xml">RSS</a></p>
</footer>
<script src="{root}app.js" defer></script>
</body>
</html>
"""


def story_path(cid: str) -> str:
    """Where a story's own page lives, relative to the site root."""
    return f"story/{cid}.html"


def count_html(ctx: Ctx, n: int, cls: str = "c-count") -> str:
    """Just the number of outlets, big, with a hidden full label for screen readers."""
    label = f"{ctx.n(n)}{'' if ctx.ui == 'bn' else ' '}{ctx.t['outlets']}"
    return f'<span class="{cls}" title="{esc(label)}"><span aria-hidden="true">{esc(ctx.n(n))}</span><span class="sr">{esc(label)}</span></span>'


def card(ctx: Ctx, cl: dict, show_when: bool = True, extra: bool = False, root: str = "") -> str:
    when = f'<time datetime="{esc(cl["latest"])}">{esc(ctx.when(cl["latest"]))}</time>' if show_when else ""
    return (
        f'<article class="card{" extra" if extra else ""}" data-lang="{esc(cl["lang"])}">'
        '<div class="c-main">'
        f'<h3 lang="{esc(cl["lang"])}"><a href="{root}{esc(story_path(cl["id"]))}">{esc(cl["title"])}</a></h3>'
        f"{when}</div>"
        f'{count_html(ctx, cl["n_outlets"])}'
        "</article>"
    )


def _window_label(ctx: Ctx, minutes: int) -> str:
    if minutes % 60 == 0:
        return ctx.t["lb_hour"].format(n=ctx.n(minutes // 60))
    return ctx.t["lb_minutes"].format(n=ctx.n(minutes))


def _lb_rows(ctx: Ctx, rows: list) -> str:
    t = ctx.t
    if not rows:
        return f'<p class="empty">{esc(t["lb_empty"])}</p>'
    out = []
    for r in rows:
        new = f'<span class="lb-new">{esc(t["lb_new"])}</span>' if r["is_new"] else ""
        out.append(
            f'<li class="lb-row" data-lang="{esc(r["lang"])}">'
            '<span class="lb-rank" aria-hidden="true"></span>'
            '<div class="lb-main">'
            f'<a class="lb-title" lang="{esc(r["lang"])}" href="{esc(story_path(r["id"]))}">{esc(r["title"])}</a>'
            f'<div class="lb-sub">{new}<time datetime="{esc(r["latest"])}">{esc(ctx.when(r["latest"]))}</time></div>'
            "</div>"
            f'{count_html(ctx, r["n"], "c-count lb-count")}'
            "</li>"
        )
    return f'<ol class="lb-list">{"".join(out)}</ol>'


def poll_box(ctx: Ctx, poll: dict, firebase_url: str = "") -> str:
    """Today's reader poll. The page shows the question; the browser handles the vote (static/app.js)."""
    if not poll:
        return ""
    t = ctx.t
    kind = t.get(f"poll_kind_{poll['category']}", t["poll_kind_custom"])
    story = ""
    st = poll.get("story")
    if st:
        link = f'<a href="{esc(story_path(st["id"]))}">{esc(st["title"])}</a>'
        story = f'<p class="poll-story" lang="{esc(st["lang"])}"><span class="poll-story-tag">{esc(t["poll_story_label"])}</span> {link}</p>'
    opts = "".join(
        f'<li><button type="button" class="poll-opt" data-i="{i}"><span class="po-text">{esc(o)}</span>'
        f'<span class="po-bar" aria-hidden="true"></span><span class="po-pct"></span></button></li>'
        for i, o in enumerate(poll["options"])
    )
    attrs = (
        f'data-poll="{esc(poll["id"])}" data-n="{len(poll["options"])}" data-backend="{esc(firebase_url)}" '
        f'data-thanks="{esc(t["poll_thanks"])}" data-votes="{esc(t["poll_votes"])}" '
        f'data-no-total="{esc(t["poll_no_total"])}" data-failed="{esc(t["poll_load_failed"])}" data-see="{esc(t["poll_see"])}" '
        f'data-bn="{"1" if ctx.ui == "bn" else ""}"'
    )
    return (
        f'<aside id="poll" class="poll" aria-labelledby="poll-q" {attrs}>'
        f'<div class="poll-head"><h3>{esc(t["poll_title"])}</h3><span class="poll-kind">{esc(kind)}</span></div>'
        f"{story}"
        f'<p id="poll-q" class="poll-q">{esc(poll["question"])}</p>'
        f'<ul class="poll-opts">{opts}</ul>'
        '<p class="poll-status" role="status" aria-live="polite"></p>'
        f'<p class="poll-note muted">{esc(t["poll_note"])}</p>'
        "</aside>"
    )


def leaderboard(ctx: Ctx, lb: dict, poll: dict = None, firebase_url: str = "") -> str:
    """The 'trending now' box: hot stories this hour and today, with today's poll beside it."""
    t = ctx.t
    hour_label = _window_label(ctx, lb["minutes"])
    hour_first = bool(lb["hour"])  # nothing ranks in the last hour yet? open on today's board
    side = poll_box(ctx, poll, firebase_url)
    cols_cls = "lb-cols" if side else "lb-cols solo"
    return (
        '<section id="trending" class="lb" data-tabs>'
        f'<div class="lb-head"><h2>{esc(t["trending"])}</h2>'
        '<div class="tabbar small" role="group">'
        f'<button type="button" data-tab="hour" aria-pressed="{"true" if hour_first else "false"}">{esc(hour_label)}</button>'
        f'<button type="button" data-tab="day" aria-pressed="{"false" if hour_first else "true"}">{esc(t["lb_day"])}</button>'
        "</div></div>"
        f'<p class="muted lb-note">{esc(t["lb_note"])}</p>'
        f'<div class="{cols_cls}">'
        '<div class="lb-boards">'
        f'<div class="lb-panel" data-panel="hour"{"" if hour_first else " hidden"}><h3 class="sr">{esc(hour_label)}</h3>{_lb_rows(ctx, lb["hour"])}</div>'
        f'<div class="lb-panel" data-panel="day"{" hidden" if hour_first else ""}><h3 class="sr">{esc(t["lb_day"])}</h3>{_lb_rows(ctx, lb["day"])}</div>'
        "</div>"
        f"{side}"
        "</div></section>"
    )


def _people_rows(ctx: Ctx, rows: list, kind: str) -> str:
    t = ctx.t
    if not rows:
        return f'<p class="empty">{esc(t["people_empty"])}</p>'
    peak = rows[0]["n"] or 1
    out = []
    for r in rows:
        name = r["name"].get(ctx.ui) or r["name"].get("bn")
        sub = t["stories_n"].format(n=ctx.n(r["stories"]))
        out.append(
            '<li class="pp-row">'
            '<span class="lb-rank" aria-hidden="true"></span>'
            '<div class="pp-main">'
            f'<a class="pp-name" href="{esc(topic_path(r["id"]))}">{esc(name)}</a>'
            f'<span class="pp-sub">{esc(sub)}</span>'
            f'<span class="pp-bar" aria-hidden="true"><span style="width:{max(6, round(100 * r["n"] / peak))}%"></span></span>'
            "</div>"
            f'<span class="pp-n" title="{esc(t["headlines_n"].format(n=ctx.n(r["n"])))}">{esc(ctx.n(r["n"]))}</span>'
            "</li>"
        )
    return f'<ol class="pp-list">{"".join(out)}</ol>'


def people_board(ctx: Ctx, board: dict) -> str:
    """Who and what got the most headlines in the last 24 hours."""
    if not board or not (board.get("person") or board.get("topic")):
        return ""
    t = ctx.t
    first = "person" if board.get("person") else "topic"
    second = "topic" if first == "person" else "person"
    label = {"person": t["people_person"], "topic": t["people_topic"]}
    panels = "".join(
        f'<div class="pp-panel" data-panel="{k}"{"" if k == first else " hidden"}>'
        f'<h3 class="sr">{esc(label[k])}</h3>{_people_rows(ctx, board.get(k, []), k)}</div>'
        for k in (first, second)
    )
    return (
        '<section id="people" class="people" data-tabs>'
        f'<div class="lb-head"><h2>{esc(t["people_title"])}</h2>'
        '<div class="tabbar small" role="group">'
        + "".join(
            f'<button type="button" data-tab="{k}" aria-pressed="{"true" if k == first else "false"}">{esc(label[k])}</button>'
            for k in (first, second)
        )
        + "</div></div>"
        f'<p class="muted lb-note">{esc(t["people_sub"])}. {esc(t["people_note"])}</p>'
        f"{panels}</section>"
    )


def lead_banner(ctx: Ctx, ld: dict) -> str:
    """One big story: photo, headline, short summary, and how many outlets reported it."""
    if not ld:
        return ""
    t = ctx.t
    tag = t["lead_hour"] if ld["period"] == "hour" else t["lead_day"]
    photo = ""
    if ld.get("img"):
        src = href(ld["img"])
        if src.startswith("http://"):
            src = "https://" + src[len("http://"):]
        photo = (
            f'<figure class="lead-photo"><img src="{esc(src)}" alt="" referrerpolicy="no-referrer" decoding="async" '
            "onerror=\"this.closest('.lead').classList.add('noimg')\">"
            f'<figcaption>{esc(t["photo"])}: {esc(ctx.outlet_name(ld["credit"]))}</figcaption></figure>'
        )
    desc = f'<p class="lead-desc" lang="{esc(ld["lang"])}">{esc(ld["desc"])}</p>' if ld.get("desc") else ""
    count = t["lead_count"].format(n=ctx.n(ld["n"]))
    return (
        f'<section id="lead" class="lead{"" if photo else " noimg"}" aria-label="{esc(tag)}">'
        f'<a class="lead-link" href="{esc(story_path(ld["id"]))}">'
        f"{photo}"
        '<div class="lead-body">'
        f'<span class="lead-tag">{esc(tag)}</span>'
        f'<h2 class="lead-title" lang="{esc(ld["lang"])}">{esc(ld["title"])}</h2>'
        f"{desc}"
        f'<p class="lead-count">{esc(count)} · {esc(ctx.when(ld["latest"]))}</p>'
        "</div></a></section>"
    )


def cgroup(ctx: Ctx, clusters: list, initial: int, cls: str = "") -> str:
    """A list of rows with a button. Rows past `initial` open with the button, and close again with it.
    Without JavaScript every row simply shows."""
    t = ctx.t
    if not clusters:
        return f'<p class="empty">{esc(t["empty"])}</p>'
    rows = "".join(card(ctx, c, extra=i >= initial) for i, c in enumerate(clusters))
    btn = (
        f'<button type="button" class="more" data-more="{esc(t["more"])}" data-less="{esc(t["less"])}" '
        f'data-bn="{"1" if ctx.ui == "bn" else ""}">{esc(t["more"])}</button>'
        if len(clusters) > initial else ""
    )
    return f'<div class="cgroup {cls}" data-initial="{initial}"><div class="grid">{rows}</div>{btn}</div>'


def _list_section(ctx: Ctx, sec_id: str, title: str, clusters: list, initial: int) -> str:
    return f'<section id="{sec_id}" class="list"><h2>{esc(title)}</h2>{cgroup(ctx, clusters, initial)}</section>'


def category_section(ctx: Ctx, sec_id: str, title: str, tabs: list, initial: int) -> str:
    """Latest stories with one tab per section. tabs: [(key, label, clusters)]. The first tab opens first."""
    tabs = [x for x in tabs if x[2] or x[0] == "all"]
    bar = "".join(
        f'<button type="button" data-tab="{esc(k)}" aria-pressed="{"true" if i == 0 else "false"}">{esc(label)}</button>'
        for i, (k, label, _) in enumerate(tabs)
    )
    panels = "".join(
        f'<div class="cat-panel" data-panel="{esc(k)}"{"" if i == 0 else " hidden"}>{cgroup(ctx, cl, initial)}</div>'
        for i, (k, label, cl) in enumerate(tabs)
    )
    return (
        f'<section id="{sec_id}" class="list cats" data-tabs><h2>{esc(title)}</h2>'
        f'<div class="tabbar scroll" role="group" aria-label="{esc(ctx.t["cats_label"])}">{bar}</div>{panels}</section>'
    )


def home(ctx: Ctx, top: list, latest: list, lb: dict = None, board: dict = None, cats: list = None, poll: dict = None) -> str:
    """cats: [(key, label, clusters)] for the section tabs. board: people and topics. poll: today's poll."""
    t = ctx.t
    initial = int(ctx.cfg.get("initial_rows", 8))
    firebase_url = (ctx.cfg.get("poll_firebase_url") or "").rstrip("/")
    tabs = cats if cats is not None else [("all", t["all"], latest)]
    body = (
        f'<h1 class="sr">{esc(ctx.cfg["site_name"])}</h1>'
        f"{lead_banner(ctx, (lb or {}).get('lead'))}"
        f"{leaderboard(ctx, lb, poll, firebase_url) if lb else ''}"
        f"{people_board(ctx, board)}"
        f"{_list_section(ctx, 'top', t['top'], top, initial)}"
        f"{category_section(ctx, 'latest', t['latest_title'], tabs, initial)}"
    )
    return page(ctx, "", body, root="", canonical_path="", lang_toggle=True)


def topic_path(ent_id: str) -> str:
    return f"topic/{ent_id}.html"


def topic_page(ctx: Ctx, row: dict, clusters: list) -> str:
    """One name or subject: every story from the last 24 hours that carries it."""
    t = ctx.t
    name = row["name"].get(ctx.ui) or row["name"].get("bn")
    cards = "".join(card(ctx, c, root="../") for c in clusters) or f'<p class="empty">{esc(t["empty"])}</p>'
    intro = t["topic_intro"].format(h=ctx.n(row["n"]), s=ctx.n(row["stories"]))
    body = (
        f'<p class="crumb"><a href="../#people">{esc(t["people_title"])}</a></p>'
        f'<h1>{esc(name)}</h1><p class="muted">{esc(intro)} {esc(t["people_note"])}</p>'
        f'<div class="grid">{cards}</div>'
    )
    return page(
        ctx, name, body, root="../", desc=f"{name}: {intro}", canonical_path=topic_path(row["id"]), lang_toggle=True,
    )


def archive_day(ctx: Ctx, ymd: str, clusters: list) -> str:
    cards = "".join(card(ctx, c, root="../") for c in clusters) or f'<p class="empty">{esc(ctx.t["empty"])}</p>'
    label = ctx.day_label(ymd)
    body = (
        f'<p class="crumb"><a href="../">{esc(ctx.t["archive"])}</a></p>'
        f'<h1>{esc(label)}</h1><div class="grid">{cards}</div>'
    )
    return page(
        ctx, f'{ctx.t["archive_title"]}: {label}', body, root="../",
        desc=f'{label}: {ctx.t["archive_intro"]}', canonical_path=f"archive/{ymd}.html", lang_toggle=True,
    )


def archive_index(ctx: Ctx, days: list) -> str:
    """days: [(ymd, story_count)] newest first."""
    rows = "".join(
        f'<li><a href="{esc(ymd)}.html">{esc(ctx.day_label(ymd))}</a> <span class="muted">· {esc(ctx.n(n))} {esc(ctx.t["stories"])}</span></li>'
        for ymd, n in days
    ) or f'<li class="empty">{esc(ctx.t["empty"])}</li>'
    body = f'<h1>{esc(ctx.t["archive_title"])}</h1><p>{esc(ctx.t["archive_intro"])}</p><ul class="days">{rows}</ul>'
    return page(ctx, ctx.t["archive_title"], body, root="../", desc=ctx.t["archive_intro"], canonical_path="archive/")


def _is_google(url: str) -> bool:
    return urlsplit(url).netloc.lower().endswith("news.google.com")


def story(ctx: Ctx, cl: dict, summary: dict = None) -> str:
    """One story's own page: a short summary on top, then a link to every outlet's report."""
    t = ctx.t
    summary = summary or {}
    arts = sorted(cl["articles"], key=lambda a: a["pub"], reverse=True)
    lang = cl["lang"]
    if summary.get("desc"):
        box = (
            f'<p class="sum-text" lang="{esc(lang)}">{esc(summary["desc"])}</p>'
            f'<p class="sum-from">{esc(t["story_summary_from"])}: {esc(ctx.outlet_name(summary.get("credit", "")))}</p>'
        )
    else:
        box = f'<p class="sum-text">{esc(t["story_no_summary"].format(n=ctx.n(cl["n_outlets"])))}</p>'
    rows = "".join(
        '<li class="src-row">'
        f'<a class="src-link" href="{esc(href(a["url"]))}" target="_blank" rel="noopener noreferrer">'
        f'<span class="src-name">{esc(ctx.outlet_name(a["outlet"]))}</span>'
        f'<span class="src-title" lang="{esc(a.get("lang", lang))}">{esc(a["title"])}</span></a>'
        f'<time datetime="{esc(a["pub"])}">{esc(ctx.when(a["pub"]))}</time>'
        "</li>"
        for a in arts
    )
    notes = f'<p class="muted src-note">{esc(t["story_note"])}</p>'
    if any(_is_google(a["url"]) for a in arts):
        notes += f'<p class="muted src-note">{esc(t["story_google"])}</p>'
    meta = (
        f'<p class="story-meta">{esc(t["story_total"].format(n=ctx.n(cl["n_outlets"])))}'
        f' · {esc(t["story_first"])}: <time datetime="{esc(cl["first"])}">{esc(ctx.when(cl["first"]))}</time>'
        f' · {esc(t["story_last"])}: <time datetime="{esc(cl["latest"])}">{esc(ctx.when(cl["latest"]))}</time></p>'
    )
    body = (
        f'<p class="crumb"><a href="../">{esc(t["back"])}</a></p>'
        '<article class="story">'
        f'<h1 class="story-title" lang="{esc(lang)}">{esc(cl["title"])}</h1>'
        f"{meta}"
        f'<section class="story-sum" aria-label="{esc(t["story_summary"])}"><h2>{esc(t["story_summary"])}</h2>{box}</section>'
        f'<section class="story-src"><h2>{esc(t["story_reports"])} ({esc(ctx.n(len(arts)))})</h2>'
        f'<ul class="src-list">{rows}</ul>{notes}</section>'
        "</article>"
    )
    return page(
        ctx, cl["title"], body, root="../",
        desc=summary.get("desc") or t["story_no_summary"].format(n=ctx.n(cl["n_outlets"])),
        canonical_path=story_path(cl["id"]),
    )


def about(ctx: Ctx) -> str:
    t = ctx.t
    srcs = "".join(
        f'<li><a href="{esc(href(f["home"]))}" target="_blank" rel="noopener noreferrer">{esc(f["name"])}</a></li>'
        for f in ctx.outlets.values()
        if f.get("enabled", True) and f.get("home")
    )
    body = (
        f'<h1>{esc(t["about_title"])}</h1><p>{esc(t["about_p1"])}</p><p>{esc(t["about_p2"])}</p><p>{esc(t["about_p3"])}</p><p>{esc(t["about_p4"])}</p><p>{esc(t["about_p5"])}</p>'
        f'<h2>{esc(t["sources"])}</h2><ul class="plain">{srcs}</ul>'
    )
    return page(ctx, t["about_title"], body, root="", desc=t["about_p1"], canonical_path="about.html")


def not_found(ctx: Ctx) -> str:
    """Self-contained: this page is served at unknown paths, so relative links would break."""
    t = ctx.t
    home_url = ctx.site_url + "/" if ctx.site_url else "/"
    return (
        f'<!doctype html><html lang="{ctx.ui}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>404 | {esc(ctx.cfg["site_name"])}</title>'
        '<style>body{font-family:"Noto Sans Bengali",system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;text-align:center}</style>'
        f'</head><body><div><h1>404</h1><p>{esc(t["not_found"])}</p><p><a href="{esc(home_url)}">{esc(t["back"])}</a></p></div></body></html>'
    )


def rss(ctx: Ctx, top: list) -> str:
    def x(s):
        return html.escape(str(s), quote=False)

    link = ctx.site_url + "/" if ctx.site_url else "./"
    items = []
    for c in top:
        names = ", ".join(ctx.outlet_name(o) for o in c["outlets"])
        pub = format_datetime(datetime.fromisoformat(c["latest"]).astimezone(timezone.utc))
        items.append(
            "<item>"
            f"<title>{x(c['title'])}</title>"
            f"<link>{x(href(ctx.abs_url(story_path(c['id']))))}</link>"
            f"<guid isPermaLink=\"false\">{x(c['id'])}</guid>"
            f"<pubDate>{pub}</pubDate>"
            f"<description>{x(ctx.t['reported_by'] + ': ' + names)}</description>"
            "</item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<title>{x(ctx.cfg['site_name'])}</title><link>{x(link)}</link>"
        f"<description>{x(ctx.cfg['tagline'])}</description><language>{ctx.ui}</language>"
        + "".join(items)
        + "</channel></rss>"
    )


def sitemap(ctx: Ctx, archive_days: list, story_ids: list = ()) -> str:
    urls = ["", "about.html", "archive/"] + [f"archive/{d}.html" for d in archive_days] + [story_path(i) for i in story_ids]
    body = "".join(f"<url><loc>{html.escape(ctx.abs_url(u))}</loc></url>" for u in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>'


def robots(ctx: Ctx) -> str:
    out = "User-agent: *\nAllow: /\n"
    if ctx.site_url:
        out += f"Sitemap: {ctx.site_url}/sitemap.xml\n"
    return out


def site_root_path(site_url: str) -> str:
    return urlsplit(site_url).path.rstrip("/") if site_url else ""
