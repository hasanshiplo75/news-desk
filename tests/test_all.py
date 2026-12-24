"""Run:  python -m unittest discover -s tests -v   (from the project folder)"""
import json
import shutil
import tempfile
import unittest
from datetime import timezone
from pathlib import Path

from aggregator import build, trending
from aggregator.feeds import _load_one, is_junk_title, parse_feed, pick_due, strip_source
from aggregator.text import canon_url, clean_title, tokens

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
NOW = "2026-12-24T09:00:00Z"


class TextTests(unittest.TestCase):
    def test_bangla_words_keep_vowel_signs(self):
        self.assertIn("লঘুচাপ", tokens("বঙ্গোপসাগরে লঘুচাপ, ৩ নম্বর সংকেত"))

    def test_suffix_variants_match(self):
        self.assertEqual(tokens("সিলিন্ডার"), tokens("সিলিন্ডারের"))

    def test_bangla_digits_become_ascii(self):
        self.assertIn("1450", tokens("১৪৫০ টাকা"))

    def test_clean_title_strips_tags(self):
        self.assertEqual(clean_title("<b>Hello</b> &amp; world"), "Hello & world")

    def test_canon_url_drops_tracking_and_bad_schemes(self):
        self.assertEqual(canon_url("https://Ex.com/a?utm_source=x&id=2#frag"), "https://ex.com/a?id=2")
        self.assertEqual(canon_url("javascript:alert(1)"), "")


class ParseTests(unittest.TestCase):
    def test_rss_atom_and_sitemap(self):
        tz = timezone.utc
        rss = parse_feed((FIX / "prothom-alo.xml").read_bytes(), tz)
        atom = parse_feed((FIX / "atom-test.xml").read_bytes(), tz)
        sm = parse_feed((FIX / "sitemap-test.xml").read_bytes(), tz)
        self.assertEqual(len(rss), 4)
        self.assertTrue(rss[0]["pub"] is not None)
        self.assertEqual(atom[0]["link"], "https://example.com/atom/1")
        self.assertEqual(sm[0]["title"], "Sitemap entry about a new bridge opening ceremony")
        self.assertEqual(sm[0]["pub"].hour, 21)  # 03:10 +06:00 is 21:10 UTC the day before


class RenderTests(unittest.TestCase):
    def test_card_escapes_quotes_and_markup(self):
        from datetime import datetime
        from aggregator import render
        now = datetime.fromisoformat("2026-12-24T09:00:00+00:00")
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        ctx = render.Ctx(cfg, [{"id": "x", "name": 'Evil "News" <b>', "home": "https://e.com"}], now)
        cl = {"id": "1", "lang": "en", "title": 'He said "hi" & <left>', "rep_url": 'https://e.com/a?x="1"&y=2',
              "rep_outlet": "x", "articles": [{"outlet": "x", "title": "t", "url": 'https://e.com/a?x="1"&y=2', "pub": now.isoformat()}],
              "outlets": ["x"], "n_outlets": 1, "first": now.isoformat(), "latest": now.isoformat()}
        out = render.card(ctx, cl)
        self.assertNotIn('"hi"', out)
        self.assertNotIn("<left>", out)
        self.assertNotIn("<b>", out)
        self.assertIn("&amp;", out)


GOOGLE_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google News</title>
<item><title>এলপিজির দাম বাড়ল, ১২ কেজির সিলিন্ডার ১৪৫০ টাকা - যুগান্তর</title>
<link>https://news.google.com/rss/articles/AAA?oc=5</link><pubDate>Thu, 24 Dec 2026 08:30:00 GMT</pubDate>
<source url="https://www.jugantor.com">যুগান্তর</source></item>
<item><title>বৃহস্পতিবার, ২৪ ডিসেম্বর ২০২৬ / যুগান্তর ইপেপার - যুগান্তর</title>
<link>https://news.google.com/rss/articles/BBB?oc=5</link><pubDate>Thu, 24 Dec 2026 00:10:00 GMT</pubDate>
<source url="https://www.jugantor.com">যুগান্তর</source></item>
<item><title>Tax talks - stalled again - Dhaka Tribune</title>
<link>https://news.google.com/rss/articles/CCC?oc=5</link><pubDate>Thu, 24 Dec 2026 07:00:00 GMT</pubDate>
<source url="https://www.dhakatribune.com">Dhaka Tribune</source></item>
</channel></rss>"""

SLOPPY_FEED = """

<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Rates & fees rise again this month</title><link>https://e.com/1</link><pubDate>Thu, 24 Dec 2026 08:00:00 +0000</pubDate></item>
<item><title><![CDATA[Cabinet <approves> the new budget plan]]></title><link>https://e.com/2</link></item>
</channel></rss>"""


class FeedOptionTests(unittest.TestCase):
    CFG = {"user_agent": "t", "max_items_per_feed": 60}
    NOW = __import__("datetime").datetime.fromisoformat("2026-12-24T09:00:00+00:00")

    def load(self, xml, feed):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / f"{feed['id']}.xml").write_text(xml, encoding="utf-8")
            return _load_one(feed, self.CFG, tmp, self.NOW, timezone.utc)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_google_news_suffix_is_removed_and_epaper_skipped(self):
        arts, health = self.load(GOOGLE_FEED, {"id": "g", "name": "G", "url": "u", "lang": "bn", "gnews": True})
        titles = [a["title"] for a in arts]
        self.assertTrue(health["ok"])
        self.assertIn("এলপিজির দাম বাড়ল, ১২ কেজির সিলিন্ডার ১৪৫০ টাকা", titles)
        self.assertIn("Tax talks - stalled again", titles)  # only the last ' - Outlet' goes
        self.assertEqual(len(titles), 2)  # the e-paper index page is dropped

    def test_strip_source_leaves_plain_titles_alone(self):
        self.assertEqual(strip_source("A plain headline with no outlet name"), "A plain headline with no outlet name")
        self.assertEqual(strip_source("Headline here - Outlet", "Outlet"), "Headline here")

    def test_shift_hours_fixes_mislabelled_time(self):
        feed = {"id": "s", "name": "S", "url": "u", "lang": "en"}
        xml = GOOGLE_FEED.replace("08:30:00 GMT", "14:30:00 +0000")
        late, _ = self.load(xml, dict(feed))
        fixed, _ = self.load(xml, dict(feed, shift_hours=-6))
        key = "এলপিজির"
        pub_late = [a["pub"] for a in late if key in a["title"]][0]
        pub_fixed = [a["pub"] for a in fixed if key in a["title"]][0]
        self.assertTrue(pub_late.startswith("2026-12-24T09:00"))  # 14:30 is in the future, so it is clamped to "now"
        self.assertTrue(pub_fixed.startswith("2026-12-24T08:30"))

    def test_sloppy_rss_still_parses(self):
        rows = parse_feed(SLOPPY_FEED.encode("utf-8"), timezone.utc)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["title"], "Rates & fees rise again this month")
        self.assertEqual(rows[1]["link"], "https://e.com/2")


def _cluster(cid, arts):
    outlets = []
    for a in arts:
        if a["outlet"] not in outlets:
            outlets.append(a["outlet"])
    arts = sorted(arts, key=lambda a: a["pub"])
    return {"id": cid, "lang": "bn", "title": f"Story {cid}", "rep_url": arts[0]["url"], "rep_outlet": arts[0]["outlet"],
            "articles": arts, "outlets": outlets, "n_outlets": len(outlets), "first": arts[0]["pub"], "latest": arts[-1]["pub"]}


def _art(outlet, minutes_ago, n):
    from datetime import datetime, timedelta
    now = datetime.fromisoformat(NOW.replace("Z", "+00:00"))
    return {"outlet": outlet, "url": f"https://x/{outlet}/{n}", "title": "t", "lang": "bn", "pub": (now - timedelta(minutes=minutes_ago)).isoformat()}


class TrendingTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime
        self.now = datetime.fromisoformat(NOW.replace("Z", "+00:00"))
        self.tz = timezone(__import__("datetime").timedelta(hours=6))
        self.clusters = [
            # four outlets, three of them inside the last hour
            _cluster("a", [_art("o1", 200, 1), _art("o2", 40, 2), _art("o3", 30, 3), _art("o4", 10, 4)]),
            # two outlets, both inside the last hour: new story
            _cluster("b", [_art("o1", 50, 5), _art("o2", 20, 6)]),
            # three outlets but only one inside the last hour: not hot this hour
            _cluster("c", [_art("o1", 300, 7), _art("o2", 280, 8), _art("o3", 5, 9)]),
            # one outlet only
            _cluster("d", [_art("o1", 5, 10), _art("o1", 4, 11)]),
        ]

    def test_hour_board_counts_only_outlets_inside_the_window(self):
        rows = trending.board(self.clusters, self.now.replace(hour=8), min_outlets=2)
        self.assertEqual([r["id"] for r in rows], ["a", "b"])
        self.assertEqual([r["n"] for r in rows], [3, 2])
        self.assertFalse(rows[0]["is_new"])  # story a began 200 minutes ago
        self.assertTrue(rows[1]["is_new"])

    def test_single_outlet_stories_never_rank(self):
        ids = [r["id"] for r in trending.board(self.clusters, self.now.replace(hour=0), min_outlets=2)]
        self.assertNotIn("d", ids)

    def test_day_board_is_sorted_most_outlets_first(self):
        lb = trending.build(self.clusters, self.now, self.tz, {"min_outlets_for_top": 2})
        counts = [r["n"] for r in lb["day"]]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(lb["day"][0]["id"], "a")

    def test_active_outlets_counts_headlines(self):
        top = trending.active_outlets(self.clusters, self.now.replace(hour=0))
        self.assertEqual(top[0][0], "o1")
        self.assertEqual(dict(top)["o1"], 5)

    def test_leaderboard_html_escapes_titles(self):
        from aggregator import render
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        ctx = render.Ctx(cfg, [{"id": "o1", "name": "<i>One</i>", "home": "https://e.com"}], self.now)
        rows = trending.board(self.clusters, self.now.replace(hour=0), 2)
        rows[0]["title"] = '<script>alert("x")</script>'
        lb = {"minutes": 60, "since_hour": "", "since_day": "", "hour": rows, "day": rows, "active_day": [("o1", 3)]}
        out = render.leaderboard(ctx, lb)
        self.assertNotIn("<script>", out)
        self.assertNotIn("<i>One</i>", out)
        self.assertIn("lb-panel", out)


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out, self.data = self.tmp / "site", self.tmp / "data"
        args = ["--fixtures", str(FIX), "--feeds", str(ROOT / "tests/feeds.test.json"),
                "--out", str(self.out), "--data", str(self.data), "--now", NOW]
        self.assertEqual(build.main(args), 0)
        self.args = args
        self.top = json.loads((self.out / "data.json").read_text(encoding="utf-8"))["top"]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def titles_of(self, cl):
        return {a["outlet"] for a in cl["articles"]}

    def test_same_event_is_grouped(self):
        sizes = {c["lang"] + str(len(c["articles"])) for c in self.top}
        self.assertIn("bn3", sizes)
        # LPG story: three outlets
        lpg = [c for c in self.top if "এলপিজি" in c["title"] and c["lang"] == "bn"]
        self.assertEqual(len(lpg), 1)
        self.assertEqual(lpg[0]["n_outlets"], 3)

    def test_look_alike_stories_stay_apart(self):
        for c in self.top:
            joined = " ".join(a["title"] for a in c["articles"])
            self.assertFalse("আমদানি" in joined and "দাম বাড়ল" in joined)
            self.assertFalse("গণশুনানি" in joined and "এলপিজি" in joined)
            self.assertFalse("নতুন নিয়ম" in joined and "টস" in joined)

    def test_languages_are_not_mixed(self):
        for c in self.top:
            self.assertEqual({a["lang"] for a in c["articles"]}, {c["lang"]})

    def test_broken_feed_does_not_stop_build(self):
        health = json.loads((self.data / "feed_health.json").read_text(encoding="utf-8"))
        bad = [h for h in health if not h["ok"]]
        self.assertEqual([h["id"] for h in bad], ["broken-feed"])

    def test_files_exist(self):
        for name in ["index.html", "about.html", "404.html", "rss.xml", "robots.txt", "style.css", "app.js", "favicon.svg", "archive/index.html", "archive/2026-12-24.html"]:
            self.assertTrue((self.out / name).exists(), name)

    def test_html_is_escaped(self):
        page = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", page)
        self.assertEqual(page.count("<script"), 1)  # only our own app.js tag

    def test_second_run_adds_no_duplicates(self):
        before = json.loads((self.data / "state.json").read_text(encoding="utf-8"))["items"]
        self.assertEqual(build.main(self.args), 0)
        after = json.loads((self.data / "state.json").read_text(encoding="utf-8"))["items"]
        self.assertEqual(len(before), len(after))

    def test_home_page_has_the_trending_box(self):
        page = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="trending"', page)
        lb = json.loads((self.out / "data.json").read_text(encoding="utf-8"))["trending"]
        self.assertGreaterEqual(len(lb["day"]), 3)
        self.assertTrue(all(r["n"] >= 2 for r in lb["day"]))
        self.assertEqual([r["n"] for r in lb["day"]], sorted([r["n"] for r in lb["day"]], reverse=True))
        self.assertTrue(lb["active_day"])

    def test_all_feeds_down_and_no_data_refuses_to_publish(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        code = build.main(["--fixtures", str(empty), "--feeds", str(ROOT / "tests/feeds.test.json"),
                           "--out", str(self.tmp / "s2"), "--data", str(self.tmp / "d2"), "--now", NOW])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()


class RotationAndJunkTests(unittest.TestCase):
    def test_junk_titles_are_caught_and_real_ones_kept(self):
        for t in ("২০২৬-১২-২৪ / যুগান্তর ইপেপার", "দৈনিক আমাদের সময় ই-পেপার - ২৪ ডিসেম্বর ২০২৬ - পাতা ৯",
                  "24 Dec 2026 / Page 3 / Second Edition", "Video Gallery / Bangladesh Pratidin / Highest Circulated Newspaper",
                  "সর্বশেষ খবর / ব্রেকিং নিউজ, বাংলাদেশ ও বিশ্ব সংবাদ", "Rtv Sokaler Songbad / সকালের সংবাদ / ২৪ ডিসেম্বর , ২০২৬ / 10 AM / Rtv"):
            self.assertTrue(is_junk_title(t), t)
        for t in ("চীনের জে-১০সিই যুদ্ধবিমান কিনছে বাংলাদেশ", "Gold prices rise by Tk1,526 per bhori",
                  "রাজধানীসহ দেশের বিভিন্ন স্থানে ৫.১ মাত্রার ভূমিকম্প অনুভূত"):
            self.assertFalse(is_junk_title(t), t)

    def test_every_google_feed_gets_a_turn(self):
        from datetime import datetime, timedelta
        feeds = [{"id": f"f{i}"} for i in range(54)]
        t0 = datetime.fromisoformat("2026-12-24T00:00:00+00:00")
        seen = set()
        for k in range(4):  # two hours of 30-minute runs
            chosen, later = pick_due(feeds, t0 + timedelta(minutes=30 * k), 27, 30)
            self.assertEqual(len(chosen), 27)
            self.assertEqual(len(chosen) + len(later), 54)
            seen |= {f["id"] for f in chosen}
        self.assertEqual(len(seen), 54)

    def test_small_list_is_read_in_full(self):
        from datetime import datetime
        feeds = [{"id": "a"}, {"id": "b"}]
        chosen, later = pick_due(feeds, datetime.fromisoformat("2026-12-24T00:00:00+00:00"), 27, 30)
        self.assertEqual((len(chosen), len(later)), (2, 0))
