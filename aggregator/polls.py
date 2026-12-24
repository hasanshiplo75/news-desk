"""The daily reader poll.

One neutral question a day, rotating politics -> economy -> world. Two kinds:
  - "importance": how important is today's biggest story of that kind to you?
  - "bank": a balanced question written in polls.json.
A question you write in polls.json under "overrides" for a date wins over both.
The chosen poll is saved in data/poll.json, so it stays the same all day.
This module only picks the question. Votes are handled in the reader's browser (see static/app.js).
"""
import json
from datetime import date, datetime
from pathlib import Path

DEFAULT_CATEGORIES = ["politics", "economy", "international"]


def _lang_block(block: dict, ui: str) -> dict:
    return block.get(ui) or block.get("bn") or {}


def pick(cfg: dict, polls: dict, clusters: list, day: date, ui: str, now: datetime, hours: int = 24) -> dict:
    """Choose today's poll. Returns {id, category, kind, question, options, story}."""
    cats = polls.get("categories") or DEFAULT_CATEGORIES
    n = day.toordinal()
    cat = cats[n % len(cats)]
    ymd = day.isoformat()

    over = (polls.get("overrides") or {}).get(ymd)
    if over:
        block = _lang_block(over, ui) if ("bn" in over or "en" in over) else over
        return {
            "id": f"{ymd}-custom", "category": over.get("category", cat), "kind": "custom",
            "question": block["question"], "options": list(block["options"]), "story": None,
        }

    bank = (polls.get("bank") or {}).get(cat) or []
    use_importance = ((n // len(cats)) % 2 == 0) or not bank
    if use_importance:
        story = top_story(clusters, cat, now, hours, cfg.get("min_outlets_for_top", 2))
        if story:
            block = _lang_block(polls["importance"], ui)
            return {
                "id": f"{ymd}-{cat}-story", "category": cat, "kind": "importance",
                "question": block["question"], "options": list(block["options"]),
                "story": {"id": story["id"], "title": story["title"], "lang": story["lang"], "n": story["n_outlets"]},
            }
    if bank:
        item = bank[(n // (2 * len(cats))) % len(bank)]
        block = _lang_block(item, ui)
        return {
            "id": f"{ymd}-{cat}-q", "category": cat, "kind": "bank",
            "question": block["question"], "options": list(block["options"]), "story": None,
        }
    return {}


def top_story(clusters: list, cat: str, now: datetime, hours: int, min_outlets: int):
    """The story of this category that most outlets reported in the last `hours` hours."""
    best = None
    for c in clusters:
        if c.get("cat") != cat or c["n_outlets"] < min_outlets:
            continue
        if (now - datetime.fromisoformat(c["latest"])).total_seconds() > hours * 3600:
            continue
        key = (c["n_outlets"], c["latest"])
        if best is None or key > best[0]:
            best = (key, c)
    return best[1] if best else None


def choose_for_today(cfg, polls, clusters, day, ui, now, saved: dict) -> dict:
    """Keep the poll chosen earlier today (same date and language). Otherwise pick a new one."""
    if saved and saved.get("date") == day.isoformat() and saved.get("ui") == ui and saved.get("poll"):
        return saved["poll"]
    return pick(cfg, polls, clusters, day, ui, now)


def load(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
