"""Sort stories into categories and count how often people and topics are named.

No AI and no paid service. Everything comes from word lists in lexicon.json, which anyone can edit.
Matching works on word stems (the same stemmer the grouping step uses), so "তারেক রহমানের" still
matches "তারেক রহমান". A story's category is the one most of its headlines point to.
"""
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from .text import tokens

CATEGORY_TABS = ["national", "politics", "economy", "international", "sports", "entertainment"]
STRONG_WEIGHT = 2
THRESHOLD = 3  # a headline with no strong word needs this many weak points to leave "national"
ENTITY_BONUS = STRONG_WEIGHT


class Phrases:
    """Find many words or short phrases inside a list of tokens."""

    def __init__(self, entries):
        """entries: iterable of (phrase, key, weight)."""
        self.first = defaultdict(list)
        self.tokens = set()
        for phrase, key, weight in entries:
            seq = tuple(tokens(phrase))
            if seq:
                self.first[seq[0]].append((seq, key, weight))
                self.tokens.update(seq)

    def scan(self, toks: list, strong: Counter = None) -> Counter:
        """Total weight per key, counting each distinct phrase once. `strong` (optional) counts strong hits."""
        found, score = set(), Counter()
        for i, t in enumerate(toks):
            for seq, key, weight in self.first.get(t, ()):
                if (key, seq) not in found and tuple(toks[i:i + len(seq)]) == seq:
                    found.add((key, seq))
                    score[key] += weight
                    if strong is not None and weight >= STRONG_WEIGHT:
                        strong[key] += 1
        return score

    def keys(self, toks: list) -> set:
        return set(self.scan(toks))


class Lexicon:
    def __init__(self, data: dict):
        cats = data["categories"]
        self.order = cats["order"]
        self.names = cats["names"]
        entries = []
        for cat in self.order:
            for w in cats[cat].get("strong", []):
                entries.append((w, cat, 2))
            for w in cats[cat].get("weak", []):
                entries.append((w, cat, 1))
        self.cat_phrases = Phrases(entries)
        self.bd = Phrases([(w, "bd", 1) for w in cats.get("bd_markers", [])])
        self.people = data.get("people", [])
        self.topics = data.get("topics", [])
        self.entities = {}
        ent_entries = []
        for kind, rows in (("person", self.people), ("topic", self.topics)):
            for row in rows:
                self.entities[row["id"]] = {**row, "kind": kind}
                for a in row["aliases"]:
                    ent_entries.append((a, row["id"], 1))
        self.ent_phrases = Phrases(ent_entries)

    @classmethod
    def load(cls, path) -> "Lexicon":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    # ----- categories -----

    def headline_category(self, title: str) -> str:
        toks = tokens(title)
        strong = Counter()
        score = self.cat_phrases.scan(toks, strong)
        for ent_id in self.ent_phrases.keys(toks):
            cat = self.entities[ent_id].get("cat")
            if cat:
                score[cat] += ENTITY_BONUS
                strong[cat] += 1
        if self.bd.keys(toks):
            score["international"] = 0  # the story is about Bangladesh, so it is not "world" news
        best, best_score = "national", 0
        for cat in self.order:  # earlier categories win ties
            if (strong[cat] >= 1 or score[cat] >= THRESHOLD) and score[cat] > best_score:
                best, best_score = cat, score[cat]
        return best

    def classify(self, cluster: dict) -> str:
        titles = list(dict.fromkeys(a["title"] for a in cluster["articles"]))
        votes = Counter(self.headline_category(t) for t in titles)
        votes.pop("national", None)
        if not votes:
            return "national"
        top = max(self.order, key=lambda c: (votes[c], -self.order.index(c)))
        return top if votes[top] * 3 >= len(titles) else "national"

    def tag(self, clusters: list) -> None:
        for c in clusters:
            c["cat"] = self.classify(c)

    def category_name(self, cat: str, ui: str) -> str:
        return self.names.get(cat, {}).get(ui) or self.names.get(cat, {}).get("bn", cat)

    # ----- people and topics -----

    def mentions(self, clusters: list, since: datetime) -> dict:
        """{entity id: {'n': headlines, 'clusters': {cluster id: headlines}}} for headlines since `since`."""
        out = {}
        for c in clusters:
            for a in c["articles"]:
                if datetime.fromisoformat(a["pub"]) < since:
                    continue
                for ent_id in self.ent_phrases.keys(tokens(a["title"])):
                    row = out.setdefault(ent_id, {"n": 0, "clusters": Counter()})
                    row["n"] += 1
                    row["clusters"][c["id"]] += 1
        return out

    def leaderboard(self, clusters: list, since: datetime, size: int = 8, min_n: int = 2) -> dict:
        """{'person': [...], 'topic': [...]}, each row: id, name{bn,en}, n, stories, cluster_ids."""
        by_id = {c["id"]: c for c in clusters}
        found = self.mentions(clusters, since)
        board = {"person": [], "topic": []}
        for ent_id, row in found.items():
            if row["n"] < min_n:
                continue
            ent = self.entities[ent_id]
            ids = sorted(row["clusters"], key=lambda i: (by_id[i]["n_outlets"], by_id[i]["latest"]), reverse=True)
            board[ent["kind"]].append(
                {"id": ent_id, "name": ent["name"], "n": row["n"], "stories": len(row["clusters"]), "cluster_ids": ids}
            )
        for kind in board:
            board[kind].sort(key=lambda r: (-r["n"], -r["stories"], r["id"]))
            board[kind] = board[kind][:size]
        return board

    def category_counts(self, clusters: list, since: datetime) -> list:
        """[(category, headlines since `since`)] biggest first, 'national' included."""
        count = Counter()
        for c in clusters:
            n = sum(1 for a in c["articles"] if datetime.fromisoformat(a["pub"]) >= since)
            if n:
                count[c.get("cat") or self.classify(c)] += n
        return sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))

    def unmatched_phrases(self, clusters: list, since: datetime, limit: int = 15) -> list:
        """Frequent word pairs that no list covers yet. A hint for what to add to lexicon.json."""
        known = self.ent_phrases.tokens | self.cat_phrases.tokens | self.bd.tokens
        count = Counter()
        for c in clusters:
            for a in c["articles"]:
                if datetime.fromisoformat(a["pub"]) < since:
                    continue
                toks = tokens(a["title"])
                for pair in set(zip(toks, toks[1:])):
                    if any(t in known or t.isdigit() or len(t) < 3 for t in pair):
                        continue
                    count[pair] += 1
        return [(" ".join(p), n) for p, n in count.most_common(limit) if n >= 3]

