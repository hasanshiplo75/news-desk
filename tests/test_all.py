"""Run:  python -m unittest discover -s tests -v   (from the project folder)"""
import json
import shutil
import tempfile
import unittest
from datetime import timezone
from pathlib import Path

from aggregator import build
from aggregator.feeds import parse_feed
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

    def test_all_feeds_down_and_no_data_refuses_to_publish(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        code = build.main(["--fixtures", str(empty), "--feeds", str(ROOT / "tests/feeds.test.json"),
                           "--out", str(self.tmp / "s2"), "--data", str(self.tmp / "d2"), "--now", NOW])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
