"""Build the whole site.  Run:  python -m aggregator.build

Options (all optional):
  --fixtures DIR   read feeds from DIR/<feed id>.xml instead of the internet (for tests)
  --feeds FILE     feed list (default feeds.json)
  --config FILE    settings (default config.json)
  --out DIR        where the finished site goes (default site)
  --data DIR       where saved state goes (default data)
  --social-out DIR where the Facebook cards and queue.json go (default: social_out next to the site folder; not part of the site)
  --now ISO_TIME   pretend it is this time (for tests)
"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import lead, polls, render, social, topics, trending
from .cluster import group
from .feeds import fetch_all, load_json

ROOT = Path(__file__).resolve().parent.parent


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def merge_state(items: dict, new: list, now: datetime, keep_days: int) -> dict:
    seen_titles = {(a["outlet"], a["title"].lower()) for a in items.values()}
    for a in new:
        key = (a["outlet"], a["title"].lower())
        old = items.get(a["url"])
        if old is not None:
            for k in ("img", "desc"):
                if a.get(k) and not old.get(k):
                    old[k] = a[k]
            continue
        if key in seen_titles:
            continue
        items[a["url"]] = a
        seen_titles.add(key)
    cutoff = now - timedelta(days=keep_days)
    return {u: a for u, a in items.items() if datetime.fromisoformat(a["pub"]) >= cutoff}


def update_archive(data_dir: Path, clusters: list, ctx: render.Ctx, cfg: dict) -> None:
    """Save each day's most widely reported stories. Past days stay as they were."""
    today = ctx.now.astimezone(ctx.tz).date()
    for d in (today, today - timedelta(days=1)):
        ymd = d.isoformat()
        mine = [
            c for c in clusters
            if c["n_outlets"] >= cfg["min_outlets_for_top"]
            and datetime.fromisoformat(c["first"]).astimezone(ctx.tz).date() == d
        ]
        if not mine:
            continue
        path = data_dir / "archive" / f"{ymd}.json"
        old = read_json(path, {}).get("clusters", [])
        new_urls = {a["url"] for c in mine for a in c["articles"]}
        kept = [c for c in old if not any(a["url"] in new_urls for a in c["articles"])]
        merged = sorted(kept + mine, key=lambda c: (-c["n_outlets"], c["first"]))[: cfg["archive_top_count"]]
        write_json(path, {"date": ymd, "clusters": merged})


def load_archive(data_dir: Path) -> dict:
    out = {}
    for p in sorted((data_dir / "archive").glob("*.json")):
        obj = read_json(p, None)
        if obj and obj.get("clusters"):
            out[obj["date"]] = obj["clusters"]
    return out


def health_table(health: list) -> str:
    lines = ["| Feed | Status | Items | Note |", "|---|---|---|---|"]
    for h in health:
        status = "ok" if h["ok"] else ("next hour" if h.get("later") else "ERROR")
        lines.append(f"| {h['id']} | {status} | {h['items']} | {h['error'] or ''} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixtures")
    ap.add_argument("--feeds", default=str(ROOT / "feeds.json"))
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    ap.add_argument("--out", default=str(ROOT / "site"))
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--social-out")
    ap.add_argument("--now")
    args = ap.parse_args(argv)

    cfg = load_json(args.config)
    feeds = load_json(args.feeds)["feeds"]
    out, data_dir = Path(args.out), Path(args.data)
    now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(timezone.utc)
    ctx = render.Ctx(cfg, feeds, now)

    new_arts, health = fetch_all(feeds, cfg, now, fixtures=args.fixtures)
    table = health_table(health)
    print(table)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("### Feed health\n\n" + table + "\n")
    write_json(data_dir / "feed_health.json", health)

    state = read_json(data_dir / "state.json", {"items": {}})
    items = merge_state(state.get("items", {}), new_arts, now, cfg["keep_days"])
    meta = state.get("meta", {})  # photos and summaries read from story pages, kept for a few days
    write_json(data_dir / "state.json", {"updated": now.isoformat(), "items": items, "meta": meta})

    cutoff = now - timedelta(hours=cfg["window_hours"])
    window = [a for a in items.values() if datetime.fromisoformat(a["pub"]) >= cutoff]
    if not window and not any(h["ok"] for h in health):
        print("No feed worked and there is no saved data. Not publishing an empty site.", file=sys.stderr)
        return 2

    clusters = []
    for lang in sorted({a["lang"] for a in window}):
        clusters += group([a for a in window if a["lang"] == lang], cfg["similarity_threshold"], cfg["window_hours"])

    lexicon = topics.Lexicon.load(ROOT / "lexicon.json")
    lexicon.tag(clusters)

    top_cut = now - timedelta(hours=cfg["top_hours"])
    top = [
        c for c in clusters
        if c["n_outlets"] >= cfg["min_outlets_for_top"] and datetime.fromisoformat(c["latest"]) >= top_cut
    ]
    top = sorted(top, key=lambda c: (c["n_outlets"], c["latest"]), reverse=True)[: cfg["top_count"]]
    latest = sorted(clusters, key=lambda c: c["latest"], reverse=True)[: cfg["latest_count"]]

    board = lexicon.leaderboard(
        clusters, top_cut, int(cfg.get("people_size", 8)), int(cfg.get("people_min_headlines", 2))
    )
    per_cat = int(cfg.get("category_count", 30))
    cat_tabs = [("all", ctx.t["all"], latest)] + [
        (cat, lexicon.category_name(cat, ctx.ui),
         sorted((c for c in clusters if c["cat"] == cat), key=lambda c: c["latest"], reverse=True)[:per_cat])
        for cat in topics.CATEGORY_TABS
    ]

    saved_poll = read_json(data_dir / "poll.json", {})
    today = now.astimezone(ctx.tz).date()
    poll = polls.choose_for_today(
        cfg, polls.load(ROOT / "polls.json"), clusters, today, ctx.ui, now, saved_poll
    )
    if poll and saved_poll.get("poll") != poll:
        write_json(data_dir / "poll.json", {"date": today.isoformat(), "ui": ctx.ui, "poll": poll})

    lb = trending.build(clusters, now, ctx.tz, cfg)
    direct_ids = {f["id"] for f in feeds if f.get("enabled", True) and not f.get("gnews")}
    lb["lead"] = lead.pick(
        lb, clusters, direct_ids, meta, now, cfg["user_agent"], None if args.fixtures else lead.fetch_meta
    )
    ld = lb["lead"]
    lead_line = (
        f"Lead story: {ld['n']} outlets, photo: {ld['credit'] or 'none'}, summary: {'yes' if ld['desc'] else 'no'}"
        if ld else "Lead story: none (no story reported by 2 or more outlets)"
    )
    print(lead_line)

    chosen, social_why = social.choose(clusters, now, cfg, social.read_state(data_dir), ctx.tz)

    update_archive(data_dir, clusters, ctx, cfg)
    archive = load_archive(data_dir)

    # Every story that a page links to gets its own page on this site. The lead comes first so it gets
    # the first pick of the small budget for reading outlet pages.
    by_id = {c["id"]: c for c in clusters}
    pages = {}
    if ld and ld["id"] in by_id:
        pages[ld["id"]] = by_id[ld["id"]]
    for c in top + latest + chosen:
        pages.setdefault(c["id"], c)
    for r in lb["hour"] + lb["day"]:
        if r["id"] in by_id:
            pages.setdefault(r["id"], by_id[r["id"]])
    for day_clusters in archive.values():
        for c in day_clusters:
            pages.setdefault(c["id"], c)
    for _, _, tab_clusters in cat_tabs:
        for c in tab_clusters:
            pages.setdefault(c["id"], c)
    topic_pages = {}
    for kind in ("person", "topic"):
        for row in board[kind]:
            members = [by_id[i] for i in row["cluster_ids"][: int(cfg.get("topic_page_stories", 30))] if i in by_id]
            topic_pages[row["id"]] = (row, members)
            for c in members:
                pages.setdefault(c["id"], c)
    if poll and poll.get("story") and poll["story"]["id"] in by_id:
        pages.setdefault(poll["story"]["id"], by_id[poll["story"]["id"]])

    fetch = None if args.fixtures else lead.fetch_meta
    budget = {"left": int(cfg.get("story_fetch_per_run", 8))}
    may_fetch = {c["id"] for c in top[: int(cfg.get("story_fetch_top", 15))]} | ({ld["id"]} if ld else set())
    summaries = {
        cid: lead.find_summary(c, direct_ids, meta, now, cfg["user_agent"], fetch if cid in may_fetch else None, budget)
        for cid, c in pages.items()
    }
    pages_line = (
        f"Story pages: {len(pages)}, with a publisher summary: {sum(1 for v in summaries.values() if v['desc'])}"
    )
    print(pages_line)
    cat_line = "Sections (headlines, last 24 h): " + ", ".join(
        f"{c} {n}" for c, n in lexicon.category_counts(clusters, top_cut)
    )
    people_line = "In the news: " + (
        ", ".join(f"{r['name']['en']} {r['n']}" for r in board["person"][:5]) or "no people"
    )
    poll_line = f"Poll: {poll['id']} ({poll['kind']})" if poll else "Poll: none"
    guess = ", ".join(f"{p} ({n})" for p, n in lexicon.unmatched_phrases(clusters, top_cut))
    for line in (cat_line, people_line, poll_line):
        print(line)
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n**" + lead_line + "**\n\n**" + pages_line + "**\n\n" + cat_line + "\n\n" + people_line + "\n\n" + poll_line + "\n")
            if guess:
                fh.write("\nWord pairs seen often that lexicon.json does not know yet: " + guess + "\n")

    # Picture cards for Facebook. They go to a folder outside the site; a later workflow step posts them.
    # A story without a sharp, usable photo gets no card.
    chrome = "" if args.fixtures else social.find_chrome()
    skipped = 0
    try:
        queue, skipped = social.make_cards(
            chosen, ctx, lexicon, direct_ids, meta, now, cfg,
            Path(args.social_out) if args.social_out else out.parent / "social_out",
            None if args.fixtures else lead.fetch_meta,
            None if args.fixtures else social.fetch_image,
            (lambda page, path: social.render_png(page, path, chrome)) if chrome else None,
        )
    except Exception as exc:  # cards are a bonus: they must never stop the site from being built
        print(f"Cards failed: {exc}", file=sys.stderr)
        queue = []
    social_line = "Facebook cards: " + (
        "; ".join(f"{q['n']} outlets, photo: {q['photo_credit']} {q['photo_url']}" for q in queue)
        if queue else f"none ({social_why or f'{skipped} stories had no sharp photo' if skipped else 'no card could be made'})"
    )
    print(social_line)
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n" + social_line + "\n")

    meta = lead.prune_cache(meta, now)
    write_json(data_dir / "state.json", {"updated": now.isoformat(), "items": items, "meta": meta})

    if out.exists():
        shutil.rmtree(out)
    (out / "archive").mkdir(parents=True)
    (out / "story").mkdir()
    (out / "topic").mkdir()
    for f in (ROOT / "static").iterdir():
        shutil.copy(f, out / f.name)

    (out / "index.html").write_text(render.home(ctx, top, latest, lb, board, cat_tabs, poll), encoding="utf-8")
    (out / "about.html").write_text(render.about(ctx), encoding="utf-8")
    (out / "404.html").write_text(render.not_found(ctx), encoding="utf-8")
    days = sorted(archive, reverse=True)
    for ymd in days:
        (out / "archive" / f"{ymd}.html").write_text(render.archive_day(ctx, ymd, archive[ymd]), encoding="utf-8")
    (out / "archive" / "index.html").write_text(
        render.archive_index(ctx, [(d, len(archive[d])) for d in days]), encoding="utf-8"
    )
    for cid, c in pages.items():
        (out / "story" / f"{cid}.html").write_text(render.story(ctx, c, summaries.get(cid)), encoding="utf-8")
    for ent_id, (row, members) in topic_pages.items():
        (out / "topic" / f"{ent_id}.html").write_text(render.topic_page(ctx, row, members), encoding="utf-8")
    (out / "rss.xml").write_text(render.rss(ctx, top), encoding="utf-8")
    (out / "robots.txt").write_text(render.robots(ctx), encoding="utf-8")
    if ctx.site_url:
        (out / "sitemap.xml").write_text(render.sitemap(ctx, days, [i for i, c in pages.items() if c["n_outlets"] >= cfg["min_outlets_for_top"]]), encoding="utf-8")
    write_json(out / "data.json", {"generated": now.isoformat(), "top": top, "latest": latest, "trending": lb, "people": board, "poll": poll})

    print(
        f"Built {len(clusters)} story groups ({len(top)} top, "
        f"{len(lb['hour'])} hot this hour, {len(lb['day'])} hot today) from {len(window)} headlines into {out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
