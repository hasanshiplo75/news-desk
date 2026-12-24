"""Group headlines about the same event. No AI model, no paid service.

Method: each headline becomes a TF-IDF vector of its content words. A new
headline joins the best matching group if it is similar enough, close in time,
and shares at least two content words with a member. Otherwise it starts a new group.
"""
import hashlib
import math
from collections import Counter, defaultdict
from datetime import datetime

from .text import tokens

MAX_GROUP = 40


def _unit(vec: dict) -> dict:
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return {k: v / norm for k, v in vec.items()}


def _dot(a: dict, b: dict) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(w * b.get(f, 0.0) for f, w in a.items())


class _Item:
    __slots__ = ("art", "t", "uni", "vec", "cid")

    def __init__(self, art):
        self.art = art
        self.t = datetime.fromisoformat(art["pub"])
        toks = tokens(art["title"])
        self.uni = set(toks)
        self.vec = {f: 1.0 for f in self.uni}
        self.cid = -1


def group(arts: list, threshold: float = 0.34, max_gap_hours: float = 36.0) -> list:
    """Return groups of articles. Each group is a dict with id, lang, title, articles, outlets."""
    items = [_Item(a) for a in arts]
    n = len(items)
    if not n:
        return []
    df = Counter()
    for it in items:
        df.update(it.vec.keys())
    idf = {f: math.log((n + 1) / (c + 1)) + 1.0 for f, c in df.items()}
    for it in items:
        it.vec = _unit({f: idf[f] for f in it.vec})
    items.sort(key=lambda x: x.t)

    index = defaultdict(list)
    common_cut = max(25, int(0.08 * n))
    clusters = []  # {"members": [idx], "centroid": {feature: weight}}
    for i, it in enumerate(items):
        cand = set()
        for u in it.uni:
            lst = index.get(u)
            if lst and len(lst) <= common_cut:
                cand.update(lst)
        best_sim, best_c = 0.0, None
        for j in cand:
            o = items[j]
            if (it.t - o.t).total_seconds() > max_gap_hours * 3600:
                continue
            sim = _dot(it.vec, o.vec)
            if len(it.uni & o.uni) < 2 and sim < 0.6:
                continue
            c = clusters[o.cid]
            if len(c["members"]) >= MAX_GROUP:
                continue
            if sim > best_sim:
                best_sim, best_c = sim, o.cid
        joined = False
        if best_c is not None and best_sim >= threshold:
            cen = clusters[best_c]["centroid"]
            norm = math.sqrt(sum(v * v for v in cen.values())) or 1.0
            if _dot(it.vec, cen) / norm >= threshold * 0.5:
                it.cid = best_c
                clusters[best_c]["members"].append(i)
                for f, w in it.vec.items():
                    cen[f] = cen.get(f, 0.0) + w
                joined = True
        if not joined:
            it.cid = len(clusters)
            clusters.append({"members": [i], "centroid": dict(it.vec)})
        for u in it.uni:
            index[u].append(i)

    out = []
    for c in clusters:
        mem = [items[i] for i in c["members"]]
        mem.sort(key=lambda x: x.t)
        if len(mem) > 1:
            def centrality(x):
                return sum(_dot(x.vec, y.vec) for y in mem if y is not x)
            rep = max(mem, key=centrality)
        else:
            rep = mem[0]
        arts_sorted = [m.art for m in mem]
        outlets = []
        for a in arts_sorted:
            if a["outlet"] not in outlets:
                outlets.append(a["outlet"])
        out.append(
            {
                "id": hashlib.sha1(arts_sorted[0]["url"].encode("utf-8")).hexdigest()[:10],
                "lang": rep.art["lang"],
                "title": rep.art["title"],
                "rep_url": rep.art["url"],
                "rep_outlet": rep.art["outlet"],
                "articles": arts_sorted,
                "outlets": outlets,
                "n_outlets": len(outlets),
                "first": arts_sorted[0]["pub"],
                "latest": arts_sorted[-1]["pub"],
            }
        )
    return out
