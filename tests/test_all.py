"""Run:  python -m unittest discover -s tests -v   (from the project folder)"""
import json
import shutil
import tempfile
import unittest
from datetime import timezone
from pathlib import Path

from aggregator import build, lead, trending
from aggregator.feeds import _load_one, clean_desc, clean_img, is_junk_title, parse_feed, pick_due, strip_source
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


PAGE = b"""<html><head><meta charset="utf-8"><title>x</title>
<meta property="og:image" content="/media/lead.jpg">
<meta property="og:description" content="  A short line about the story,   with spacing.  It says enough to be useful here.  ">
</head><body><meta property="og:image" content="https://evil.example/ignored.jpg"></body></html>"""


class LeadStoryTests(unittest.TestCase):
    NOW = __import__("datetime").datetime.fromisoformat("2026-12-24T09:00:00+00:00")

    def cluster(self):
        arts = [
            {"outlet": "gnews-paper", "url": "https://news.google.com/rss/articles/X", "title": "t", "pub": "2026-12-24T08:50:00+00:00"},
            {"outlet": "direct-a", "url": "https://a.example/1", "title": "t", "pub": "2026-12-24T08:40:00+00:00"},
            {"outlet": "direct-b", "url": "https://b.example/2", "title": "t", "pub": "2026-12-24T08:30:00+00:00"},
        ]
        return {"id": "c1", "articles": arts}

    def test_photo_and_summary_come_out_of_feed_text(self):
        xml = (b'<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><item><title>Headline long enough here</title>'
               b'<link>https://e.com/1</link><media:content url="https://img.e.com/p.jpg" medium="image"/>'
               b'<description><![CDATA[<p>Heavy rain is expected across the coast today, the office said.</p><p>Read more</p>]]></description></item>'
               b'<item><title>Second headline long enough</title><link>https://e.com/2</link>'
               b'<media:content url="https://img.e.com/site-logo.png" medium="image"/><description>tiny</description></item></channel></rss>')
        rows = parse_feed(xml, timezone.utc)
        self.assertEqual(clean_img(rows[0]["img"]), "https://img.e.com/p.jpg")
        self.assertTrue(clean_desc(rows[0]["desc"]).startswith("Heavy rain is expected"))
        self.assertNotIn("<p>", clean_desc(rows[0]["desc"]))
        self.assertEqual(clean_img(rows[1]["img"]), "")  # a logo is not a story photo
        self.assertEqual(clean_desc(rows[1]["desc"]), "")

    def test_desc_that_only_repeats_the_headline_is_dropped(self):
        self.assertEqual(clean_desc("Heavy rain expected along the coast today", "Heavy rain expected along the coast today"), "")
        self.assertLessEqual(len(clean_desc("word " * 200)), 221)

    def test_img_must_be_http(self):
        self.assertEqual(clean_img("javascript:alert(1)"), "")
        self.assertEqual(clean_img("data:image/png;base64,AAAA"), "")
        self.assertEqual(clean_img("//cdn.e.com/a.jpg"), "https://cdn.e.com/a.jpg")

    def test_og_tags_are_read_from_the_head_only(self):
        m = lead.extract_meta(PAGE, "https://a.example/1")
        self.assertEqual(m["img"], "https://a.example/media/lead.jpg")
        self.assertTrue(m["desc"].startswith("A short line about the story, with spacing."))

    def test_page_fetch_only_for_direct_outlets_and_results_are_cached(self):
        calls = []

        def fake(url, ua):
            calls.append(url)
            return {"img": "https://img.example/" + url[-1] + ".jpg", "desc": "Summary line that is long enough to keep."}

        cache = {}
        got = lead.find_media(self.cluster(), {"direct-a", "direct-b"}, cache, self.NOW, "ua", fake)
        self.assertEqual(got["credit"], "direct-a")
        self.assertEqual(calls, ["https://a.example/1"])  # stops once it has both; never asks Google
        again = lead.find_media(self.cluster(), {"direct-a", "direct-b"}, cache, self.NOW, "ua", fake)
        self.assertEqual(again["img"], got["img"])
        self.assertEqual(len(calls), 1)

    def test_a_miss_is_not_retried_straight_away_but_later(self):
        from datetime import timedelta
        calls = []

        def nothing(url, ua):
            calls.append(url)
            return {"img": "", "desc": ""}

        cache = {}
        lead.find_media(self.cluster(), {"direct-a"}, cache, self.NOW, "ua", nothing)
        lead.find_media(self.cluster(), {"direct-a"}, cache, self.NOW + timedelta(hours=1), "ua", nothing)
        self.assertEqual(len(calls), 1)
        lead.find_media(self.cluster(), {"direct-a"}, cache, self.NOW + timedelta(hours=4), "ua", nothing)
        self.assertEqual(len(calls), 2)

    def test_network_error_does_not_stop_the_build(self):
        def boom(url, ua):
            raise OSError("down")

        got = lead.find_media(self.cluster(), {"direct-a"}, {}, self.NOW, "ua", boom)
        self.assertEqual(got, {"img": "", "credit": "", "desc": ""})


class LayoutTests(unittest.TestCase):
    """The page the reader sees: lead banner, number-only rows, short lists."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out, self.data = self.tmp / "site", self.tmp / "data"
        args = ["--fixtures", str(FIX), "--feeds", str(ROOT / "tests/feeds.test.json"),
                "--out", str(self.out), "--data", str(self.data), "--now", NOW]
        self.assertEqual(build.main(args), 0)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def page(self):
        return (self.out / "index.html").read_text(encoding="utf-8")

    def test_lead_banner_has_photo_summary_and_count(self):
        page = self.page()
        self.assertIn('id="lead"', page)
        self.assertIn('src="https://img.example.com/lpg.jpg"', page)
        self.assertIn("ভোক্তা পর্যায়ে ১২ কেজি এলপিজি", page)
        self.assertIn("টি সংবাদমাধ্যমে প্রকাশিত", page)
        self.assertIn('class="lead-count"', page)
        self.assertIn("ছবি:", page)  # photo credit

    def test_logo_image_is_not_used(self):
        self.assertNotIn("logo-default.png", self.page())

    def test_rows_show_a_number_and_no_outlet_names(self):
        page = self.page()
        self.assertNotIn('class="srcs"', page)
        self.assertIn('class="c-count', page)
        for name in ("প্রথম আলো", "জাগো নিউজ", "ঢাকা পোস্ট"):
            self.assertNotIn(f">{name}<", page.split('class="lb-active"')[0])  # only the busiest-outlets box names outlets
        self.assertNotIn("lb-bar", page)

    def test_lists_are_short_at_first(self):
        page = self.page()
        self.assertIn('class="more"', page)
        self.assertIn('class="card extra"', page)

    def test_site_is_named_beyond_bangla(self):
        page = self.page()
        self.assertIn("<title>Beyond Bangla</title>", page)
        self.assertIn('class="brand" href="./">Beyond Bangla</a>', page)
        self.assertNotIn("নিউজ ডেস্ক", page)

    def test_photo_is_not_loaded_over_plain_http(self):
        from aggregator import render
        ctx = render.Ctx(json.loads((ROOT / "config.json").read_text(encoding="utf-8")), [{"id": "o", "name": "O"}], self.tmp and __import__("datetime").datetime.fromisoformat("2026-12-24T09:00:00+00:00"))
        html_ = render.lead_banner(ctx, {"id": "1", "title": "T", "lang": "en", "url": "https://e.com/1", "n": 2, "period": "hour",
                                          "latest": "2026-12-24T08:00:00+00:00", "img": "http://cdn.e.com/a.jpg?x=1&y=2", "credit": "o", "desc": ""})
        self.assertIn('src="https://cdn.e.com/a.jpg?x=1&amp;y=2"', html_)


class StoryPageTests(unittest.TestCase):
    """Each story has its own page: summary on top, a new-tab link to every outlet below."""
    NOW = __import__("datetime").datetime.fromisoformat("2026-12-24T09:00:00+00:00")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out, self.data = self.tmp / "site", self.tmp / "data"
        args = ["--fixtures", str(FIX), "--feeds", str(ROOT / "tests/feeds.test.json"),
                "--out", str(self.out), "--data", str(self.data), "--now", NOW]
        self.assertEqual(build.main(args), 0)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ctx(self):
        from aggregator import render
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        feeds = [{"id": "d", "name": "Direct <Paper>"}, {"id": "g", "name": "Google Paper"}]
        return render.Ctx(cfg, feeds, self.NOW)

    def cluster(self):
        arts = [
            {"outlet": "d", "lang": "bn", "title": 'দাম বাড়ল "এলপিজির" <b>', "url": "https://d.example/a?x=1&y=2", "pub": "2026-12-24T08:00:00+00:00"},
            {"outlet": "g", "lang": "bn", "title": "এলপিজির দাম বাড়ল", "url": "https://news.google.com/rss/articles/ABC?oc=5", "pub": "2026-12-24T08:30:00+00:00"},
        ]
        return {"id": "abc1234567", "lang": "bn", "title": arts[0]["title"], "rep_url": arts[0]["url"], "rep_outlet": "d",
                "articles": arts, "outlets": ["d", "g"], "n_outlets": 2, "first": arts[0]["pub"], "latest": arts[1]["pub"]}

    def test_summary_comes_first_then_every_outlet_link_in_a_new_tab(self):
        from aggregator import render
        html_ = render.story(self.ctx(), self.cluster(), {"desc": "ভোক্তা পর্যায়ে দাম বেড়েছে।", "credit": "d"})
        self.assertLess(html_.index("ভোক্তা পর্যায়ে দাম বেড়েছে।"), html_.index('class="src-list"'))
        self.assertEqual(html_.count('class="src-link"'), 2)
        self.assertEqual(html_.count('target="_blank" rel="noopener noreferrer"'), 2)
        self.assertIn('href="https://d.example/a?x=1&amp;y=2"', html_)
        self.assertIn("https://news.google.com/rss/articles/ABC?oc=5", html_)
        self.assertIn("Direct &lt;Paper&gt;", html_)  # outlet names are escaped
        self.assertNotIn("<b>", html_)
        self.assertNotIn('"এলপিজির"', html_)
        self.assertIn("সারাংশের সূত্র: Direct &lt;Paper&gt;", html_)
        self.assertIn("গুগল নিউজ", html_)  # says why some links pass through Google

    def test_page_without_a_summary_says_so_plainly(self):
        from aggregator import render
        html_ = render.story(self.ctx(), self.cluster(), None)
        self.assertIn("২টি সংবাদমাধ্যম এই খবর প্রকাশ করেছে", html_)
        self.assertNotIn("সারাংশের সূত্র", html_)

    def test_no_google_note_when_no_google_link(self):
        from aggregator import render
        cl = self.cluster()
        cl["articles"] = cl["articles"][:1]
        self.assertNotIn("গুগল নিউজ", render.story(self.ctx(), cl, None))

    def test_every_home_link_goes_to_a_page_that_exists(self):
        import re
        page = (self.out / "index.html").read_text(encoding="utf-8")
        ids = set(re.findall(r'href="story/([0-9a-f]+)\.html"', page))
        self.assertGreaterEqual(len(ids), 6)
        for cid in ids:
            self.assertTrue((self.out / "story" / f"{cid}.html").exists(), cid)

    def test_home_rows_do_not_open_outlet_pages_or_google(self):
        page = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("news.google.com", page)
        self.assertNotIn('target="_blank"', page)
        self.assertIn('class="lead-link" href="story/', page)
        self.assertIn('class="lb-title"', page)

    def test_lead_story_page_has_the_publisher_summary_and_all_outlet_links(self):
        import re
        page = (self.out / "index.html").read_text(encoding="utf-8")
        cid = re.search(r'class="lead-link" href="story/([0-9a-f]+)\.html"', page).group(1)
        story_page = (self.out / "story" / f"{cid}.html").read_text(encoding="utf-8")
        self.assertIn("ভোক্তা পর্যায়ে ১২ কেজি এলপিজি", story_page)
        self.assertEqual(story_page.count('class="src-link"'), 3)
        self.assertIn('class="crumb"><a href="../">', story_page)  # path back home works from story/
        self.assertIn('href="../style.css"', story_page)

    def test_archive_rows_link_to_story_pages_too(self):
        import re
        page = (self.out / "archive" / "2026-12-24.html").read_text(encoding="utf-8")
        ids = set(re.findall(r'href="\.\./story/([0-9a-f]+)\.html"', page))
        self.assertTrue(ids)
        for cid in ids:
            self.assertTrue((self.out / "story" / f"{cid}.html").exists(), cid)

    def test_rss_and_sitemap_point_at_story_pages(self):
        rss = (self.out / "rss.xml").read_text(encoding="utf-8")
        self.assertNotIn("example.com/jagonews24", rss)
        self.assertIn("/story/", rss)

    def test_story_ids_stay_the_same_between_runs(self):
        before = sorted(p.name for p in (self.out / "story").iterdir())
        args = ["--fixtures", str(FIX), "--feeds", str(ROOT / "tests/feeds.test.json"),
                "--out", str(self.out), "--data", str(self.data), "--now", NOW]
        self.assertEqual(build.main(args), 0)
        self.assertEqual(before, sorted(p.name for p in (self.out / "story").iterdir()))

    def test_sitemap_lists_story_pages_when_site_url_is_set(self):
        from aggregator import render
        xml = render.sitemap(self.ctx(), ["2026-12-24"], ["abc1234567"])
        self.assertIn("/story/abc1234567.html", xml)


class StorySummaryTests(unittest.TestCase):
    NOW = __import__("datetime").datetime.fromisoformat("2026-12-24T09:00:00+00:00")

    def cluster(self, desc=""):
        arts = [
            {"outlet": "g1", "url": "https://news.google.com/rss/articles/X", "title": "t", "pub": "2026-12-24T08:50:00+00:00"},
            {"outlet": "direct-a", "url": "https://a.example/1", "title": "t", "pub": "2026-12-24T08:40:00+00:00", "desc": desc},
            {"outlet": "direct-b", "url": "https://b.example/2", "title": "t", "pub": "2026-12-24T08:30:00+00:00"},
        ]
        return {"id": "c1", "articles": arts}

    def test_feed_summary_is_used_without_any_page_fetch(self):
        calls = []
        got = lead.find_summary(self.cluster("Short feed summary that is long enough."), {"direct-a"}, {}, self.NOW, "ua",
                                lambda u, ua: calls.append(u) or {}, {"left": 5})
        self.assertEqual(got, {"desc": "Short feed summary that is long enough.", "credit": "direct-a"})
        self.assertEqual(calls, [])

    def test_no_fetch_without_a_fetcher_or_a_budget(self):
        self.assertEqual(lead.find_summary(self.cluster(), {"direct-a"}, {}, self.NOW, "ua")["desc"], "")
        calls = []
        lead.find_summary(self.cluster(), {"direct-a"}, {}, self.NOW, "ua", lambda u, ua: calls.append(u) or {}, {"left": 0})
        self.assertEqual(calls, [])

    def test_page_summary_is_read_from_a_direct_outlet_only_and_the_budget_is_shared(self):
        calls = []

        def fake(url, ua):
            calls.append(url)
            return {"img": "", "desc": "Read from the outlet's own share tag."}

        budget = {"left": 1}
        cache = {}
        got = lead.find_summary(self.cluster(), {"direct-a", "direct-b"}, cache, self.NOW, "ua", fake, budget)
        self.assertEqual(got["credit"], "direct-a")
        self.assertEqual(calls, ["https://a.example/1"])  # never the Google link
        self.assertEqual(budget["left"], 0)
        again = lead.find_summary(self.cluster(), {"direct-a"}, cache, self.NOW, "ua", fake, {"left": 0})
        self.assertEqual(again["desc"], got["desc"])  # now served from the cache
        self.assertEqual(len(calls), 1)

    def test_only_google_links_means_no_fetch_and_no_summary(self):
        cl = {"id": "c2", "articles": [{"outlet": "g1", "url": "https://news.google.com/rss/articles/X", "title": "t", "pub": "2026-12-24T08:50:00+00:00"}]}
        calls = []
        got = lead.find_summary(cl, {"direct-a"}, {}, self.NOW, "ua", lambda u, ua: calls.append(u) or {}, {"left": 5})
        self.assertEqual((got["desc"], calls), ("", []))

    def test_network_error_is_tolerated(self):
        def boom(url, ua):
            raise OSError("down")

        got = lead.find_summary(self.cluster(), {"direct-a", "direct-b"}, {}, self.NOW, "ua", boom, {"left": 5})
        self.assertEqual(got, {"desc": "", "credit": ""})


if __name__ == "__main__":
    unittest.main()
