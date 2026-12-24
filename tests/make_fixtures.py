"""Write sample feed files so the whole build can be tested without the internet.

Times are fixed. Run the build with  --now 2026-12-24T09:00:00Z  to match.
"""
import json
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
OUT = HERE / "fixtures"
OUT.mkdir(exist_ok=True)

# (outlet id, minutes after 2026-12-24 02:00 UTC, headline)
BN = [
    # Story 1: low pressure signal
    ("prothom-alo", 10, "বঙ্গোপসাগরে লঘুচাপ, উপকূলীয় এলাকায় ৩ নম্বর সংকেত"),
    ("jagonews24", 25, "লঘুচাপের প্রভাবে উপকূলে ৩ নম্বর স্থানীয় সংকেত"),
    ("dhaka-post", 40, "বঙ্গোপসাগরের লঘুচাপ: কক্সবাজার ও চট্টগ্রাম বন্দরে ৩ নম্বর সংকেত"),
    ("kaler-kantho", 70, "লঘুচাপের কারণে বৃষ্টির আভাস, সমুদ্রবন্দরে সংকেত"),
    # Story 2: LPG price
    ("jagonews24", 90, "এলপিজির দাম বাড়ল, ১২ কেজির সিলিন্ডার ১৪৫০ টাকা"),
    ("prothom-alo", 95, "ভোক্তা পর্যায়ে এলপিজির নতুন দাম ঘোষণা, ১২ কেজির সিলিন্ডার ১৪৫০ টাকায়"),
    ("dhaka-post", 120, "এলপিজি সিলিন্ডারের দাম বাড়াল বিইআরসি"),
    # Story 3: test cricket toss
    ("kaler-kantho", 150, "বাংলাদেশ-শ্রীলঙ্কা প্রথম টেস্টে টস জিতে ব্যাটিংয়ে বাংলাদেশ"),
    ("jagonews24", 155, "টস জিতে ব্যাটিংয়ে বাংলাদেশ, শ্রীলঙ্কার বিপক্ষে প্রথম টেস্ট"),
    # Story 4: metro rail fault
    ("dhaka-post", 200, "মেট্রোরেলে আজ সন্ধ্যায় যান্ত্রিক ত্রুটি, ২০ মিনিট ট্রেন চলাচল বন্ধ"),
    ("prothom-alo", 215, "যান্ত্রিক ত্রুটিতে মেট্রোরেল বন্ধ ২০ মিনিট"),
    # Decoys that share one word with a story above but are different events
    ("kaler-kantho", 180, "এলপিজি আমদানিতে নতুন নীতিমালা অনুমোদন"),
    ("jagonews24", 185, "টেস্ট ক্রিকেটে নতুন নিয়ম চালুর ঘোষণা আইসিসির"),
    ("prothom-alo", 190, "বিদ্যুতের দাম বাড়ানোর প্রস্তাব নিয়ে গণশুনানি"),
    # Singles
    ("dhaka-post", 230, "রাজধানীতে বইমেলার প্রস্তুতি শুরু হয়েছে"),
    ("kaler-kantho", 240, "ঢাকা বিশ্ববিদ্যালয়ে ভর্তি পরীক্ষার সময়সূচি প্রকাশ"),
    # Hostile title: must be shown as text, never as HTML
    ("jagonews24", 245, "<script>alert('x')</script> সন্দেহজনক শিরোনাম পরীক্ষা"),
]
EN = [
    ("dhaka-tribune", 30, "Low pressure in Bay of Bengal, signal 3 raised for coastal areas"),
    ("prothom-alo-en", 45, "Signal 3 hoisted at ports as low pressure forms in Bay of Bengal"),
    ("tbs", 100, "LPG price hiked, 12kg cylinder now Tk 1,450"),
    ("dhaka-tribune", 110, "Government raises LPG price to Tk 1,450 for 12kg cylinder"),
    ("tbs", 160, "Bangladesh win toss, bat first against Sri Lanka in first Test"),
    ("prothom-alo-en", 170, "Dhaka air quality ranks among the worst in the world today"),
]
BASE_H, BASE_M = 2, 0  # 02:00 UTC


def rfc822(minutes: int) -> str:
    total = BASE_H * 60 + BASE_M + minutes
    h, m = divmod(total, 60)
    return f"Thu, 24 Dec 2026 {h:02d}:{m:02d}:00 +0000"


# Some items carry a photo and a summary, like real feeds do.
EXTRA = {
    "এলপিজির দাম বাড়ল, ১২ কেজির সিলিন্ডার ১৪৫০ টাকা": (
        "https://img.example.com/lpg.jpg",
        "<p>ভোক্তা পর্যায়ে ১২ কেজি এলপিজি সিলিন্ডারের নতুন দাম কার্যকর হয়েছে আজ থেকে।</p>",
    ),
    "যান্ত্রিক ত্রুটিতে মেট্রোরেল বন্ধ ২০ মিনিট": ("https://img.example.com/logo-default.png", "short"),
}


def write_rss(feed_id: str, rows: list) -> None:
    def extra(t):
        if t not in EXTRA:
            return ""
        img, desc = EXTRA[t]
        return f'<media:content url="{img}" medium="image"/><description><![CDATA[{desc}]]></description>'

    items = "".join(
        f"<item><title>{escape(t)}</title><link>https://example.com/{feed_id}/{i}?utm_source=rss</link>"
        f"<pubDate>{rfc822(m)}</pubDate>{extra(t)}</item>"
        for i, (_, m, t) in enumerate(rows)
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">'
        f"<channel><title>{feed_id}</title>{items}</channel></rss>"
    )
    (OUT / f"{feed_id}.xml").write_text(xml, encoding="utf-8")


def main() -> None:
    for fid in {r[0] for r in BN}:
        write_rss(fid, [r for r in BN if r[0] == fid])
    for fid in {r[0] for r in EN}:
        write_rss(fid, [r for r in EN if r[0] == fid])
    # One Atom feed and one news sitemap to cover the other parsers
    atom = (
        '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>t</title>'
        '<entry><title>Atom entry about a quiet Tuesday market in town</title>'
        '<link rel="alternate" href="https://example.com/atom/1"/><updated>2026-12-24T03:00:00Z</updated></entry></feed>'
    )
    (OUT / "atom-test.xml").write_text(atom, encoding="utf-8")
    sm = (
        '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"><url><loc>https://example.com/sm/1</loc>'
        "<news:news><news:publication_date>2026-12-24T03:10:00+06:00</news:publication_date>"
        "<news:title>Sitemap entry about a new bridge opening ceremony</news:title></news:news></url></urlset>"
    )
    (OUT / "sitemap-test.xml").write_text(sm, encoding="utf-8")

    def f(i, name, lang, kind="rss"):
        return {"id": i, "name": name, "home": f"https://example.com/{i}", "url": f"https://example.com/{i}.xml", "lang": lang, "type": kind, "enabled": True}

    feeds = {
        "feeds": [
            f("prothom-alo", "প্রথম আলো", "bn"),
            f("jagonews24", "জাগো নিউজ", "bn"),
            f("dhaka-post", "ঢাকা পোস্ট", "bn"),
            f("kaler-kantho", "কালের কণ্ঠ", "bn"),
            f("dhaka-tribune", "Dhaka Tribune", "en"),
            f("prothom-alo-en", "Prothom Alo English", "en"),
            f("tbs", "The Business Standard", "en"),
            f("atom-test", "Atom Test", "en"),
            f("sitemap-test", "Sitemap Test", "en", "news_sitemap"),
            f("broken-feed", "Broken Feed", "bn"),
        ]
    }
    (HERE / "feeds.test.json").write_text(json.dumps(feeds, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
