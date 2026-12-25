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
        self.assertEqual(page.count("<script"), 2)  # our own two tags: the "js" flag and app.js
        self.assertEqual(page.count('<script src="app.js" defer>'), 1)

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
            self.assertNotIn(f">{name}<", page)  # the home page lists no outlet names at all
        self.assertNotIn("lb-bar", page)
        self.assertNotIn("lb-active", page)  # the busiest-outlets box is gone

    def test_lists_are_short_at_first_and_can_close_again(self):
        page = self.page()
        self.assertIn('class="more"', page)
        self.assertIn('class="card extra"', page)
        self.assertIn('data-less="কম দেখুন"', page)
        self.assertIn('data-more="আরও দেখুন"', page)

    def test_search_box_is_gone(self):
        page = self.page()
        self.assertNotIn('id="q"', page)
        self.assertNotIn("শিরোনাম খুঁজুন", page)
        self.assertNotIn("data-hay", page)

    def test_language_chips_sit_in_the_top_bar(self):
        page = self.page()
        bar = page.split("</header>")[0]
        self.assertIn('data-f="bn"', bar)
        self.assertIn('data-f="en"', bar)
        self.assertIn(">BN<", bar)
        self.assertIn(">EN<", bar)
        self.assertNotIn('class="filters"', page)
        story = next((self.out / "story").glob("*.html")).read_text(encoding="utf-8")
        self.assertNotIn("langsw", story)  # a story page has nothing to filter
        archive = (self.out / "archive" / "2026-12-24.html").read_text(encoding="utf-8")
        self.assertIn("langsw", archive)

    def test_latest_has_one_tab_per_section(self):
        page = self.page()
        self.assertIn('id="latest"', page)
        self.assertIn('data-tab="all"', page)
        self.assertIn('data-tab="economy"', page)  # the fixtures hold LPG and price stories
        self.assertNotIn('data-tab="entertainment"', page)  # empty sections get no tab
        first = page.split('id="latest"')[1]
        self.assertEqual(first.count("cat-panel"), first.count("data-panel="))
        self.assertEqual(first.count(" hidden>"), first.count("cat-panel") - 1)  # only the first panel is open

    def test_poll_replaces_the_outlet_ranking(self):
        page = self.page()
        self.assertIn('id="poll"', page)
        self.assertIn("আজকের জরিপ", page)
        self.assertIn("অনানুষ্ঠানিক পাঠক জরিপ", page)
        self.assertGreaterEqual(page.count('class="poll-opt"'), 3)

    def test_poll_totals_need_a_database_address(self):
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        for url, expect in (("", 'data-backend=""'), ("https://db.example.test/", 'data-backend="https://db.example.test"')):
            cfg["poll_firebase_url"] = url
            conf = self.tmp / "conf.json"
            conf.write_text(json.dumps(cfg), encoding="utf-8")
            out = self.tmp / ("site-" + ("on" if url else "off"))
            args = ["--fixtures", str(FIX), "--feeds", str(ROOT / "tests/feeds.test.json"), "--config", str(conf),
                    "--out", str(out), "--data", str(self.tmp / "data2"), "--now", NOW]
            self.assertEqual(build.main(args), 0)
            self.assertIn(expect, (out / "index.html").read_text(encoding="utf-8"))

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


class CategoryTests(unittest.TestCase):
    """Sorting stories into sections, and counting names. Word lists live in lexicon.json."""

    @classmethod
    def setUpClass(cls):
        from aggregator.topics import Lexicon
        cls.lex = Lexicon.load(ROOT / "lexicon.json")

    def cat(self, title):
        return self.lex.headline_category(title)

    def test_each_section_gets_its_own_headlines(self):
        self.assertEqual(self.cat("ক্রিকেট বিশ্বকাপে বাংলাদেশের জয়"), "sports")
        self.assertEqual(self.cat("দেশের বাজারে বাড়ল স্বর্ণের দাম"), "economy")
        self.assertEqual(self.cat("গাজায় যুদ্ধ না থামলে ফিলিস্তিনকে স্বীকৃতি দেবে যুক্তরাজ্য"), "international")
        self.assertEqual(self.cat("ইউপি নির্বাচনের দ্বিতীয় ধাপের তফসিল ঘোষণা"), "politics")
        self.assertEqual(self.cat("শাহরুখের সিনেমায় পুরোনো গান"), "entertainment")
        self.assertEqual(self.cat("Gold price rises in local market"), "economy")

    def test_plain_news_stays_national(self):
        self.assertEqual(self.cat("চুরির অপবাদে যুবককে গাছে ঝুলিয়ে নির্যাতন"), "national")
        self.assertEqual(self.cat("নতুন বই পেয়ে উচ্ছ্বসিত শিক্ষার্থীরা"), "national")

    def test_one_weak_word_is_not_enough(self):
        self.assertEqual(self.cat("মামলার রায় আজ"), "national")

    def test_stories_about_bangladesh_are_not_world_news(self):
        self.assertEqual(self.cat("ভারতের সঙ্গে বাংলাদেশের নতুন চুক্তি"), "national")
        self.assertEqual(self.cat("চীনের সঙ্গে বাংলাদেশ ব্যাংকের নতুন চুক্তি"), "economy")

    def test_word_endings_do_not_matter(self):
        self.assertEqual(self.cat("ডলারের দাম আবার বেড়েছে"), self.cat("ডলার দাম বেড়েছে"))

    def test_cluster_takes_the_section_most_headlines_point_to(self):
        arts = [
            {"title": "ক্রিকেটে টাইগারদের জয়", "outlet": "a", "pub": "2026-12-24T08:00:00+00:00"},
            {"title": "সেঞ্চুরি করলেন লিটন", "outlet": "b", "pub": "2026-12-24T08:10:00+00:00"},
            {"title": "ম্যাচ শেষে কথা বললেন কোচ", "outlet": "c", "pub": "2026-12-24T08:20:00+00:00"},
        ]
        self.assertEqual(self.lex.classify({"articles": arts}), "sports")

    def _cl(self, cid, titles, n=2):
        arts = [{"title": t, "outlet": f"o{i}", "url": f"https://e/{cid}/{i}", "pub": "2026-12-24T08:00:00+00:00"} for i, t in enumerate(titles)]
        return {"id": cid, "lang": "bn", "title": titles[0], "articles": arts, "outlets": [a["outlet"] for a in arts],
                "n_outlets": len(arts), "first": arts[0]["pub"], "latest": arts[0]["pub"], "rep_url": arts[0]["url"], "rep_outlet": "o0"}

    def test_names_are_counted_in_headlines_from_the_last_day_only(self):
        from datetime import datetime
        a = self._cl("a", ["শেখ হাসিনাকে নিয়ে নতুন দাবি", "হাসিনার প্রত্যর্পণ চেয়ে চিঠি", "Hasina extradition letter sent"])
        b = self._cl("b", ["তারেক রহমানের বক্তব্য", "তারেক রহমান দেশে ফিরছেন"])
        old = self._cl("c", ["খালেদা জিয়ার শারীরিক অবস্থা", "খালেদা জিয়া হাসপাতালে"])
        for x in old["articles"]:
            x["pub"] = "2026-12-22T08:00:00+00:00"
        since = datetime.fromisoformat("2026-12-23T09:00:00+00:00")
        board = self.lex.leaderboard([a, b, old], since)
        names = [(r["id"], r["n"]) for r in board["person"]]
        self.assertEqual(names, [("sheikh-hasina", 3), ("tarique-rahman", 2)])  # the two-day-old story is out
        self.assertEqual(board["person"][0]["cluster_ids"], ["a"])

    def test_a_single_headline_does_not_make_the_board(self):
        from datetime import datetime
        a = self._cl("a", ["ইলন মাস্ক নতুন ঘোষণা দিলেন"])
        since = datetime.fromisoformat("2026-12-23T09:00:00+00:00")
        self.assertEqual(self.lex.leaderboard([a], since)["person"], [])

    def test_lexicon_is_neutral_and_has_no_titles(self):
        data = json.loads((ROOT / "lexicon.json").read_text(encoding="utf-8"))
        for row in data["people"]:
            self.assertEqual(set(row["name"]), {"bn", "en"})
            for bad in ("প্রধানমন্ত্রী", "উপদেষ্টা", "মন্ত্রী", "Prime Minister", "Minister", "Chief"):
                self.assertNotIn(bad, row["name"]["bn"] + row["name"]["en"])
        ids = [r["id"] for r in data["people"] + data["topics"]]
        self.assertEqual(len(ids), len(set(ids)))  # ids become file names, so they must not repeat


class PeopleBoardPageTests(unittest.TestCase):
    NOW = __import__("datetime").datetime.fromisoformat("2026-12-24T09:00:00+00:00")

    def ctx(self):
        from aggregator import render
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        return render.Ctx(cfg, [{"id": "o0", "name": "O"}], self.NOW)

    def board(self):
        row = {"id": "sheikh-hasina", "name": {"bn": "শেখ হাসিনা", "en": "Sheikh Hasina"}, "n": 7, "stories": 3, "cluster_ids": ["a"]}
        top = {"id": "elections", "name": {"bn": "নির্বাচন", "en": "Elections"}, "n": 5, "stories": 2, "cluster_ids": ["a"]}
        return {"person": [row], "topic": [top]}

    def test_board_shows_counts_links_and_a_neutral_note(self):
        from aggregator import render
        html_ = render.people_board(self.ctx(), self.board())
        self.assertIn('href="topic/sheikh-hasina.html"', html_)
        self.assertIn(">শেখ হাসিনা<", html_)
        self.assertIn(">৭<", html_)  # the count, in Bangla digits
        self.assertIn("সমর্থন বা বিরোধিতা বোঝায় না", html_)
        self.assertIn('data-panel="topic" hidden', html_)  # people open first, topics on the second tab

    def test_empty_board_draws_nothing(self):
        from aggregator import render
        self.assertEqual(render.people_board(self.ctx(), {"person": [], "topic": []}), "")

    def test_topic_page_lists_its_stories_with_links_back_to_story_pages(self):
        from aggregator import render
        arts = [{"outlet": "o0", "lang": "bn", "title": "হাসিনা <i>খবর</i>", "url": "https://e/1", "pub": "2026-12-24T08:00:00+00:00"}]
        cl = {"id": "a1234567890", "lang": "bn", "title": arts[0]["title"], "rep_url": "https://e/1", "rep_outlet": "o0",
              "articles": arts, "outlets": ["o0"], "n_outlets": 1, "first": arts[0]["pub"], "latest": arts[0]["pub"]}
        html_ = render.topic_page(self.ctx(), self.board()["person"][0], [cl])
        self.assertIn('href="../story/a1234567890.html"', html_)
        self.assertIn("হাসিনা &lt;i&gt;খবর&lt;/i&gt;", html_)  # escaped
        self.assertIn('href="../style.css"', html_)


class PollTests(unittest.TestCase):
    NOW = __import__("datetime").datetime.fromisoformat("2026-12-24T09:00:00+00:00")
    CFG = {"min_outlets_for_top": 2}

    def polls(self):
        return json.loads((ROOT / "polls.json").read_text(encoding="utf-8"))

    def cl(self, cid, cat, n, latest="2026-12-24T08:00:00+00:00"):
        return {"id": cid, "cat": cat, "title": f"খবর {cid}", "lang": "bn", "n_outlets": n, "latest": latest}

    def test_category_rotates_one_day_to_the_next(self):
        from datetime import date, timedelta
        from aggregator import polls
        cats = []
        for i in range(6):
            p = polls.pick(self.CFG, self.polls(), [], date(2026, 12, 20) + timedelta(days=i), "bn", self.NOW)
            cats.append(p["category"])
        self.assertEqual(cats[:3], cats[3:])
        self.assertEqual(set(cats), {"politics", "economy", "international"})

    def test_every_question_has_a_dont_know_style_way_out(self):
        data = self.polls()
        for cat, items in data["bank"].items():
            for it in items:
                for ui in ("bn", "en"):
                    self.assertGreaterEqual(len(it[ui]["options"]), 3, it[ui]["question"])
        self.assertEqual(len(data["importance"]["bn"]["options"]), len(data["importance"]["en"]["options"]))

    def test_importance_question_names_the_biggest_story_of_the_day(self):
        from datetime import date
        from aggregator import polls
        clusters = []
        for cat in ("politics", "economy", "international"):
            clusters += [self.cl(f"{cat}-small", cat, 2), self.cl(f"{cat}-big", cat, 5),
                         self.cl(f"{cat}-old", cat, 9, "2026-12-20T08:00:00+00:00")]  # too old to count
        clusters.append(self.cl("sport", "sports", 12))  # wrong section
        kinds = set()
        for i in range(12):
            p = polls.pick(self.CFG, self.polls(), clusters, date(2026, 12, 1 + i), "bn", self.NOW)
            kinds.add(p["kind"])
            if p["kind"] == "importance":
                self.assertEqual(p["story"]["id"], f"{p['category']}-big")
                self.assertEqual(len(p["options"]), 4)
                self.assertTrue(p["id"].endswith("-politics-story") or p["id"].endswith("-economy-story") or p["id"].endswith("-international-story"))
        self.assertEqual(kinds, {"importance", "bank"})  # both kinds are used over a fortnight

    def test_no_story_falls_back_to_a_written_question(self):
        from datetime import date
        from aggregator import polls
        for i in range(12):
            day = date(2026, 12, 1 + i)
            p = polls.pick(self.CFG, self.polls(), [], day, "bn", self.NOW)
            self.assertEqual(p["kind"], "bank")
            self.assertTrue(p["question"].endswith("?"))

    def test_your_own_question_for_a_date_wins(self):
        from datetime import date
        from aggregator import polls
        data = self.polls()
        data["overrides"] = {"2026-12-24": {"category": "economy", "bn": {"question": "নিজের প্রশ্ন?", "options": ["হ্যাঁ", "না", "বলা কঠিন"]}}}
        p = polls.pick(self.CFG, data, [self.cl("b", "economy", 5)], date(2026, 12, 24), "bn", self.NOW)
        self.assertEqual((p["kind"], p["question"], p["category"]), ("custom", "নিজের প্রশ্ন?", "economy"))

    def test_the_days_poll_stays_the_same_all_day(self):
        from datetime import date
        from aggregator import polls
        saved = {"date": "2026-12-24", "ui": "bn", "poll": {"id": "keep-me", "question": "q", "options": ["a", "b"], "category": "economy", "kind": "bank", "story": None}}
        got = polls.choose_for_today(self.CFG, self.polls(), [], date(2026, 12, 24), "bn", self.NOW, saved)
        self.assertEqual(got["id"], "keep-me")
        tomorrow = polls.choose_for_today(self.CFG, self.polls(), [], date(2026, 12, 25), "bn", self.NOW, saved)
        self.assertNotEqual(tomorrow["id"], "keep-me")

    def test_build_saves_the_poll_and_it_survives_a_second_run(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            out, data = tmp / "site", tmp / "data"
            args = ["--fixtures", str(FIX), "--feeds", str(ROOT / "tests/feeds.test.json"), "--out", str(out), "--data", str(data), "--now", NOW]
            self.assertEqual(build.main(args), 0)
            first = json.loads((data / "poll.json").read_text(encoding="utf-8"))
            self.assertEqual(first["date"], "2026-12-24")
            self.assertEqual(build.main(args), 0)
            self.assertEqual(json.loads((data / "poll.json").read_text(encoding="utf-8")), first)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_poll_box_escapes_text_and_names_no_totals_without_a_database(self):
        from aggregator import render
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        ctx = render.Ctx(cfg, [], self.NOW)
        poll = {"id": "p1", "category": "economy", "kind": "bank", "question": "প্রশ্ন <b>?", "options": ["এক", "দুই <i>"], "story": None}
        html_ = render.poll_box(ctx, poll, "")
        self.assertIn("প্রশ্ন &lt;b&gt;?", html_)
        self.assertIn("দুই &lt;i&gt;", html_)
        self.assertIn('data-backend=""', html_)
        self.assertNotIn("%", html_)  # no result numbers are drawn on the server
        with_db = render.poll_box(ctx, poll, "https://demo.firebaseio.com")
        self.assertIn('data-backend="https://demo.firebaseio.com"', with_db)


class BuildExtrasTests(unittest.TestCase):
    def test_topic_pages_and_data_are_written(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            out, data = tmp / "site", tmp / "data"
            args = ["--fixtures", str(FIX), "--feeds", str(ROOT / "tests/feeds.test.json"), "--out", str(out), "--data", str(data), "--now", NOW]
            self.assertEqual(build.main(args), 0)
            self.assertTrue((out / "topic").is_dir())
            info = json.loads((out / "data.json").read_text(encoding="utf-8"))
            self.assertIn("people", info)
            self.assertIn("poll", info)
            for row in info["people"]["person"] + info["people"]["topic"]:
                self.assertTrue((out / "topic" / f"{row['id']}.html").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def _png(w, h):
    """A small valid PNG (flat grey), made without any image library."""
    import struct
    import zlib

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\x80\x80\x80" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class SocialTests(unittest.TestCase):
    NOW = None

    @classmethod
    def setUpClass(cls):
        from datetime import datetime
        cls.NOW = datetime.fromisoformat("2026-12-24T09:00:00+00:00")
        cls.cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        cls.tz = timezone(__import__("datetime").timedelta(hours=6))

    def story(self, n=5, title="বড় একটি খবর", lang="bn", age_min=30, first_min=60, url="https://a.example/1", **kw):
        from datetime import timedelta
        latest = (self.NOW - timedelta(minutes=age_min)).isoformat()
        first = (self.NOW - timedelta(minutes=first_min)).isoformat()
        arts = [{"outlet": f"o{i}", "title": title, "url": f"{url}-{i}", "pub": latest, "lang": lang} for i in range(n)]
        c = {"id": "s" + url[-1], "lang": lang, "title": title, "rep_url": arts[0]["url"], "rep_outlet": "o0",
             "articles": arts, "outlets": [a["outlet"] for a in arts], "n_outlets": n, "first": first, "latest": latest, "cat": "politics"}
        c.update(kw)
        return c

    # ----- photos
    def test_image_info_reads_png_jpeg_webp_and_refuses_the_rest(self):
        from aggregator import social
        self.assertEqual(social.image_info(_png(900, 600)), ("png", 900, 600))
        jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + b"\xff\xc0\x00\x11\x08\x02\x58\x03\x84\x03" + b"\x00" * 20
        self.assertEqual(social.image_info(jpeg), ("jpeg", 900, 600))
        webp = b"RIFF\x00\x00\x00\x00WEBPVP8X\x0a\x00\x00\x00\x00\x00\x00\x00" + (899).to_bytes(3, "little") + (599).to_bytes(3, "little")
        self.assertEqual(social.image_info(webp), ("webp", 900, 600))
        self.assertIsNone(social.image_info(b"<svg onload=alert(1)></svg>"))
        self.assertIsNone(social.image_info(b"GIF89a" + b"\x00" * 40))

    def test_photos_that_would_look_blurry_are_refused(self):
        from aggregator import social
        self.assertIsNotNone(social.check_photo(_png(1200, 800)))   # fills the card without enlarging
        self.assertIsNotNone(social.check_photo(_png(1200, 630)))   # the usual share-image size
        self.assertIsNotNone(social.check_photo(_png(900, 600)))    # enlarged about 1.27 times: still sharp
        self.assertIsNone(social.check_photo(_png(800, 450)))       # enlarged 1.7 times: blurry
        self.assertIsNone(social.check_photo(_png(600, 400)))
        self.assertIsNone(social.check_photo(_png(300, 200)))
        self.assertIsNone(social.check_photo(b""))
        self.assertIsNone(social.check_photo(b"\x89PNG\r\n\x1a\n" + b"\x00" * (social.MAX_IMG + 10)))

    def test_logos_and_shared_stand_in_pictures_are_not_photos(self):
        from aggregator import social
        meta = {f"https://p/{i}": {"img": "https://cdn/x.jpg", "t": "2026-12-24T00:00:00+00:00"} for i in range(3)}
        meta["https://p/9"] = {"img": "https://cdn/real.jpg", "t": "2026-12-24T00:00:00+00:00"}
        self.assertEqual(social.generic_images(meta), {"https://cdn/x.jpg"})
        for url in ("https://a/logo.png", "https://a/images/placeholder.jpg", "https://a/no-image.jpg", "https://a/default-thumb.jpg"):
            self.assertTrue(social.GENERIC_IMG.search(url), url)
        self.assertFalse(social.GENERIC_IMG.search("https://a/sites/default/files/2026/12/photo.jpg"))

    def test_fetch_image_refuses_odd_addresses_without_any_request(self):
        from aggregator import social
        for url in ("file:///etc/passwd", "http://127.0.0.1/a.jpg", "https://localhost/a.jpg", "ftp://x.example/a.jpg", "javascript:alert(1)"):
            self.assertIsNone(social.fetch_image(url, "ua"), url)

    def test_photo_candidates_feed_photo_first_then_cached_page_then_budget(self):
        from aggregator import social
        c = self.story(n=3)
        c["articles"][0]["img"] = "https://img.example/feed.jpg"
        meta = {c["articles"][1]["url"]: {"img": "https://img.example/cached.jpg", "desc": "", "t": self.NOW.isoformat()}}
        calls = []

        def fetch(url, ua):
            calls.append(url)
            return {"img": "https://img.example/page-" + url[-1] + ".jpg", "desc": ""}

        budget = {"left": 1}
        got = list(social.photo_candidates(c, {"o0", "o1", "o2"}, meta, self.NOW, "ua", fetch, budget))
        urls = [u for u, _ in got]
        self.assertEqual(urls[:2], ["https://img.example/feed.jpg", "https://img.example/cached.jpg"])
        self.assertEqual(len(calls), 1)  # the budget allowed exactly one page read
        self.assertEqual(budget["left"], 0)
        self.assertEqual(len(urls), 3)

    # ----- choosing
    def test_choose_lists_the_biggest_recent_unposted_stories_first(self):
        from aggregator import social
        a, b = self.story(n=5, url="https://a.example/1"), self.story(n=9, url="https://b.example/2")
        got, why = social.choose([a, b], self.NOW, self.cfg, {"posted": []}, self.tz)
        self.assertEqual([c["n_outlets"] for c in got], [9, 5])
        self.assertEqual(why, "")

    def test_choose_skips_small_old_english_and_sensitive_stories(self):
        from aggregator import social
        cases = [
            self.story(n=3, url="https://a.example/1"),
            self.story(age_min=300, url="https://a.example/2"),
            self.story(first_min=60 * 20, url="https://a.example/3"),
            self.story(lang="en", url="https://a.example/4"),
            self.story(title="কিশোরীকে ধর্ষণের অভিযোগ", url="https://a.example/5"),
        ]
        got, why = social.choose(cases, self.NOW, self.cfg, {"posted": []}, self.tz)
        self.assertEqual(got, [])
        self.assertTrue(why)

    def test_a_posted_story_is_never_posted_again_even_with_new_outlets(self):
        from aggregator import social
        c = self.story(n=8, url="https://a.example/1")
        old = {"posted": [{"id": "old", "t": (self.NOW - __import__("datetime").timedelta(hours=5)).isoformat(),
                           "urls": [c["articles"][0]["url"]]}]}
        got, _ = social.choose([c], self.NOW, self.cfg, old, self.tz)
        self.assertEqual(got, [])

    def test_gap_and_daily_cap(self):
        from datetime import timedelta
        from aggregator import social
        c = self.story()
        recent = {"posted": [{"id": "x", "t": (self.NOW - timedelta(minutes=20)).isoformat(), "urls": []}]}
        got, why = social.choose([c], self.NOW, self.cfg, recent, self.tz)
        self.assertEqual(got, [])
        self.assertIn("minutes", why)
        many = {"posted": [{"id": str(i), "t": (self.NOW - timedelta(minutes=60 + i)).isoformat(), "urls": []} for i in range(10)]}
        got, why = social.choose([c], self.NOW, self.cfg, many, self.tz)
        self.assertEqual(got, [])
        self.assertIn("today", why)
        ok = {"posted": [{"id": "x", "t": (self.NOW - timedelta(minutes=75)).isoformat(), "urls": []}]}
        got, _ = social.choose([c], self.NOW, self.cfg, ok, self.tz)
        self.assertEqual(len(got), 1)

    # ----- the card
    def test_card_html_escapes_text_and_embeds_everything(self):
        from aggregator import social
        page = social.card_html('<script>alert(1)</script> "x"', "রাজনীতি", 'A <b>"B"</b>', "২৪ ডিসেম্বর ২০২৬", "site.example",
                                (_png(900, 600), "png"), "bn")
        self.assertTrue("<script" not in page)
        self.assertTrue("A <b>" not in page)
        self.assertTrue("data:image/png;base64," in page)
        self.assertTrue("ছবি: A &lt;b&gt;" in page)
        self.assertTrue("@font-face" in page)
        self.assertTrue("http" not in page.replace("http://www.w3.org", ""))  # nothing is loaded from the internet

    def test_card_has_the_logo_and_site_name_and_no_outlet_count(self):
        from aggregator import social
        page = social.card_html("একটি খবর", "জাতীয়", "প্রথম আলো", "২৪ ডিসেম্বর ২০২৬", "mysite.example", (_png(900, 600), "png"), "bn")
        self.assertIn("<svg", page)               # the logo from static/favicon.svg
        self.assertIn("Beyond Bangla", page)
        self.assertIn("mysite.example", page)     # the address comes from the caller (site_url in config.json)
        self.assertNotIn("সংবাদমাধ্যম", page)      # no "N outlets reported this" on the card
        self.assertNotIn("class=\"num\"", page)

    def test_a_card_cannot_be_made_without_a_photo(self):
        from aggregator import social
        with self.assertRaises(ValueError):
            social.card_html("একটি খবর", "জাতীয়", "", "২৪ ডিসেম্বর ২০২৬", "site.example", None, "bn")

    def test_the_caption_is_the_headline_only(self):
        from aggregator import social
        c = self.story(n=12, title="একটি খবর")
        self.assertEqual(social.caption(c), "একটি খবর")

    def make(self, chosen, get_image, render, out, **cfg_extra):
        from aggregator import render as rnd, social, topics
        cfg = dict(self.cfg, **cfg_extra)
        ctx = rnd.Ctx(cfg, [{"id": f"o{i}", "name": f"Paper {i}"} for i in range(12)], self.NOW)
        lex = topics.Lexicon.load(ROOT / "lexicon.json")
        return social.make_cards(chosen, ctx, lex, {f"o{i}" for i in range(12)}, {}, self.NOW, cfg, out, None, get_image, render)

    def test_make_cards_uses_a_photo_with_credit_and_queues_the_link_comment(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            c = self.story(n=6)
            c["articles"][0]["img"] = "https://img.example/a.jpg"
            made = []
            q, skipped = self.make([c], lambda url, ua: (_png(1200, 800), "png"), lambda page, path: made.append((page, path)), tmp)
            self.assertEqual((len(q), skipped), (1, 0))
            self.assertEqual(q[0]["photo_credit"], "Paper 0")
            self.assertEqual(q[0]["caption"], c["title"])
            self.assertEqual(q[0]["comment"], f"{self.cfg['site_url']}/story/{c['id']}.html")
            self.assertIn("data:image/png", made[0][0])
            self.assertEqual(json.loads((tmp / "queue.json").read_text(encoding="utf-8"))[0]["id"], c["id"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_story_without_a_usable_photo_is_skipped_and_the_next_one_is_used(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            a, b = self.story(n=9, url="https://a.example/1"), self.story(n=6, url="https://b.example/2")
            a["articles"][0]["img"] = "https://img.example/a.jpg"
            b["articles"][0]["img"] = "https://img.example/b.jpg"
            made = []
            q, skipped = self.make([a, b], lambda url, ua: None if url.endswith("a.jpg") else (_png(1200, 800), "png"),
                                   lambda page, path: made.append(page), tmp)
            self.assertEqual([x["id"] for x in q], [b["id"]])
            self.assertEqual(skipped, 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_without_any_photo_nothing_is_queued(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            c = self.story(n=6)
            c["articles"][0]["img"] = "https://img.example/logo.png"   # a logo is not a photo
            q, skipped = self.make([c], lambda url, ua: (_png(1200, 800), "png"), lambda page, path: None, tmp)
            self.assertEqual((q, skipped), ([], 1))
            self.assertEqual(json.loads((tmp / "queue.json").read_text(encoding="utf-8")), [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_card_that_cannot_be_drawn_is_skipped_not_fatal(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            def boom(page, path):
                raise RuntimeError("no chrome")
            c = self.story()
            c["articles"][0]["img"] = "https://img.example/a.jpg"
            q, skipped = self.make([c], lambda url, ua: (_png(1200, 800), "png"), boom, tmp)
            self.assertEqual((q, skipped), ([], 1))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @unittest.skipUnless(__import__("aggregator.social", fromlist=["x"]).find_chrome(), "Chrome is not installed here")
    def test_real_card_is_drawn_at_the_right_size(self):
        from aggregator import social
        tmp = Path(tempfile.mkdtemp())
        try:
            page = social.card_html("বীর মুক্তিযোদ্ধার মৃত্যুতে শোক", "রাজনীতি", "প্রথম আলো", "২৪ ডিসেম্বর ২০২৬", "site.example",
                                    (_png(1200, 800), "png"), "bn")
            social.render_png(page, tmp / "c.png")
            self.assertEqual(social.image_info((tmp / "c.png").read_bytes()), ("png", social.W, social.H))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ----- posting
    def queue_dir(self, tmp):
        (tmp / "q").mkdir()
        (tmp / "q" / "s1.png").write_bytes(_png(40, 40))
        (tmp / "q" / "queue.json").write_text(json.dumps([
            {"id": "s1", "title": "T", "n": 5, "lang": "bn", "card": "s1.png", "caption": "T",
             "comment": "https://site.example/story/s1.html", "urls": ["https://a/1"]}
        ]), encoding="utf-8")
        return tmp / "q"

    ENV = {"FB_PAGE_ID": "99", "FB_PAGE_TOKEN": "tok"}

    def test_without_secrets_it_is_a_dry_run_and_posts_nothing(self):
        from aggregator import social
        tmp = Path(tempfile.mkdtemp())
        try:
            called = []
            res = social.post_queue(self.queue_dir(tmp), tmp / "d", self.NOW, self.cfg, {}, lambda *a, **k: called.append(a), lambda *a, **k: called.append(a))
            self.assertEqual(res["mode"], "dry run")
            self.assertEqual((res["posted"], called), ([], []))
            self.assertFalse((tmp / "d" / "social.json").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_it_posts_the_headline_then_the_link_as_a_comment_and_waits_for_the_gap(self):
        from datetime import timedelta
        from aggregator import social
        tmp = Path(tempfile.mkdtemp())
        try:
            sent, comments = [], []

            def fake(page_id, token, png, text, version):
                sent.append((page_id, token, len(png), text, version))
                return {"id": "1", "post_id": "99_1"}

            def comment(post_id, token, text, version):
                comments.append((post_id, token, text))
                return {"id": "c1"}

            qd = self.queue_dir(tmp)
            res = social.post_queue(qd, tmp / "d", self.NOW, self.cfg, self.ENV, fake, comment)
            self.assertEqual(res["mode"], "live")
            self.assertEqual(res["posted"][0]["fb"], "99_1")
            self.assertEqual(sent[0][:2], ("99", "tok"))
            self.assertEqual(sent[0][3], "T")                                   # caption: the headline only
            self.assertEqual(comments, [("99_1", "tok", "https://site.example/story/s1.html")])
            state = social.read_state(tmp / "d")
            self.assertEqual(state["posted"][0]["urls"], ["https://a/1"])
            self.assertFalse(state["posted"][0]["link_pending"])
            again = social.post_queue(qd, tmp / "d", self.NOW + timedelta(minutes=10), self.cfg, self.ENV, fake, comment)
            self.assertEqual(again["posted"], [])
            self.assertEqual(len(sent), 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_failed_link_comment_is_retried_on_the_next_run(self):
        from datetime import timedelta
        from aggregator import social
        tmp = Path(tempfile.mkdtemp())
        try:
            def fake(*a, **k):
                return {"post_id": "99_1"}

            def refuse(*a, **k):
                raise social.FBError(403, "Permissions error", 200)

            qd = self.queue_dir(tmp)
            res = social.post_queue(qd, tmp / "d", self.NOW, self.cfg, self.ENV, fake, refuse)
            self.assertEqual(len(res["posted"]), 1)
            self.assertIn("link comment failed", res["note"])
            self.assertIn("permission", res["note"])
            self.assertTrue(social.read_state(tmp / "d")["posted"][0]["link_pending"])
            got = []
            later = social.post_queue(qd, tmp / "d", self.NOW + timedelta(minutes=30), self.cfg, self.ENV, fake,
                                      lambda pid, tok, text, ver: got.append((pid, text)))
            self.assertEqual(got, [("99_1", "https://site.example/story/s1.html")])
            self.assertFalse(social.read_state(tmp / "d")["posted"][0]["link_pending"])
            self.assertEqual(later["posted"], [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_facebook_refusal_is_reported_and_nothing_is_recorded(self):
        from aggregator import social
        tmp = Path(tempfile.mkdtemp())
        try:
            def refuse(*a, **k):
                raise social.FBError(400, "Error validating access token", 190)

            res = social.post_queue(self.queue_dir(tmp), tmp / "d", self.NOW, self.cfg, self.ENV, refuse)
            self.assertEqual(res["posted"], [])
            self.assertIn("Facebook refused", res["note"])
            self.assertIn("expired", res["note"])
            self.assertFalse((tmp / "d" / "social.json").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_graph_calls_send_the_token_in_the_body_and_hide_it_in_errors(self):
        import io
        import urllib.error
        import urllib.request
        from unittest import mock
        from aggregator import social
        seen = {}

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def ok(req, timeout=0):
            seen["url"], seen["body"] = req.full_url, req.data
            return Resp(b'{"id":"1","post_id":"9_1"}')

        with mock.patch.object(urllib.request, "urlopen", ok):
            res = social.post_photo("99", "SECRET", _png(10, 10), "হ্যালো", "v25.0")
            self.assertEqual(res["post_id"], "9_1")
            self.assertEqual(seen["url"], "https://graph.facebook.com/v25.0/99/photos")
            self.assertNotIn("SECRET", seen["url"])
            self.assertIn(b"SECRET", seen["body"])
            self.assertIn("হ্যালো".encode("utf-8"), seen["body"])
            social.post_comment("99_1", "SECRET", "https://site.example/story/x.html", "v25.0")
            self.assertEqual(seen["url"], "https://graph.facebook.com/v25.0/99_1/comments")
            self.assertNotIn("SECRET", seen["url"])
            self.assertIn(b"message=https%3A%2F%2Fsite.example%2Fstory%2Fx.html", seen["body"])

        def bad(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(b'{"error":{"message":"Invalid token SECRET here","code":190}}'))

        with mock.patch.object(urllib.request, "urlopen", bad):
            for call in (lambda: social.post_photo("99", "SECRET", _png(10, 10), "x"), lambda: social.post_comment("9_1", "SECRET", "x")):
                with self.assertRaises(social.FBError) as cm:
                    call()
                self.assertNotIn("SECRET", str(cm.exception))
                self.assertEqual(cm.exception.code, 190)

    def test_build_writes_a_queue_outside_the_site_folder(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            args = ["--fixtures", str(FIX), "--feeds", str(ROOT / "tests/feeds.test.json"), "--out", str(tmp / "site"),
                    "--data", str(tmp / "data"), "--now", NOW]
            self.assertEqual(build.main(args), 0)
            self.assertTrue((tmp / "social_out" / "queue.json").exists())
            self.assertFalse((tmp / "site" / "social_out").exists())
            self.assertFalse(list((tmp / "site").rglob("queue.json")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
