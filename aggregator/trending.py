"""Hot topics: which stories the most outlets are reporting right now.

No AI and no guessing. A story is "hot" when many different outlets published
about it inside the time window. The window is either the last hour or today.
"""
from collections import Counter
from datetime import datetime, timedelta


def _t(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def board(clusters: list, since: datetime, min_outlets: int = 2, limit: int = 10) -> list:
    """Rank story groups by how many different outlets reported them since `since`."""
    rows = []
    for c in clusters:
        recent = [a for a in c["articles"] if _t(a["pub"]) >= since]
        if not recent:
            continue
        outlets = []
        for a in recent:
            if a["outlet"] not in outlets:
                outlets.append(a["outlet"])
        if len(outlets) < min_outlets:
            continue
        latest = max(_t(a["pub"]) for a in recent)
        link_art = max(recent, key=lambda a: a["pub"]) if c["rep_url"] not in {a["url"] for a in recent} else None
        rows.append(
            {
                "id": c["id"],
                "title": c["title"],
                "lang": c["lang"],
                "url": c["rep_url"] if link_art is None else link_art["url"],
                "outlets": outlets,
                "n": len(outlets),
                "articles": len(recent),
                "latest": latest.isoformat(),
                "all_outlets": c["n_outlets"],
                "is_new": _t(c["first"]) >= since,
            }
        )
    rows.sort(key=lambda r: (-r["n"], -r["articles"], -_t(r["latest"]).timestamp()))
    return rows[:limit]


def active_outlets(clusters: list, since: datetime, limit: int = 8) -> list:
    """Outlets ranked by how many headlines they published since `since`."""
    count = Counter()
    seen = set()
    for c in clusters:
        for a in c["articles"]:
            if a["url"] in seen or _t(a["pub"]) < since:
                continue
            seen.add(a["url"])
            count[a["outlet"]] += 1
    return count.most_common(limit)


def build(clusters: list, now: datetime, tz, cfg: dict) -> dict:
    """Everything the leaderboard box needs."""
    minutes = int(cfg.get("hour_window_minutes", 60))
    size = int(cfg.get("leaderboard_size", 10))
    min_outlets = int(cfg.get("min_outlets_for_top", 2))
    since_hour = now - timedelta(minutes=minutes)
    midnight = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    return {
        "minutes": minutes,
        "since_hour": since_hour.isoformat(),
        "since_day": midnight.isoformat(),
        "hour": board(clusters, since_hour, min_outlets, size),
        "day": board(clusters, midnight, min_outlets, size),
        "active_day": active_outlets(clusters, midnight, int(cfg.get("active_outlets_size", 8))),
    }
