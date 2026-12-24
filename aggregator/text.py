"""Text helpers: cleaning, tokenizing and light stemming for Bangla and English headlines."""
import html
import re
import unicodedata
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

BN_TO_ASCII = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
ASCII_TO_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

# A Bangla word is a run of characters in the Bengali block. Python's \w would
# cut words at vowel signs, so we use explicit ranges.
_TOKEN = re.compile(r"[\u0980-\u09FF]+|[a-z0-9]+")
_TAGS = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u00ad"), None)

BN_STOP = set(
    """এবং ও এই এ ওই সেই যে যা না কি কী তার তাদের তিনি তাঁর তাঁদের এক একটি একটা জন্য থেকে
    সঙ্গে সাথে করে করেছে করেছেন করেন করা করতে হয় হয়েছে হবে হচ্ছে হলো হল বলে বলেছেন বলেন
    নিয়ে দিয়ে আর কোনো কোন পর ফের আজ গতকাল আবার সব সকল তারা তাকে তাঁকে আমরা আমি দিন পরে আগে""".split()
)
EN_STOP = set(
    """the a an of in on at to for and or with by from as is are was were be been it its this that
    these those says say said after over new more than into will has have had not no but out up
    about amid today""".split()
)

# Longest first. Used only for matching, never shown to readers.
BN_SUFFIXES = sorted(
    ["গুলোকে", "গুলোর", "গুলো", "গুলি", "দের", "েরা", "ের", "কে", "তে", "রা", "য়", "টি", "টা", "ে", "র"],
    key=len,
    reverse=True,
)


def clean_title(raw: str) -> str:
    """Remove tags, entities and stray whitespace from a feed title."""
    s = html.unescape(raw or "")
    s = _TAGS.sub(" ", s)
    s = s.replace("\u00a0", " ")
    return _SPACE.sub(" ", s).strip()


def canon_url(url: str) -> str:
    """Return a tidy http(s) URL without tracking parameters, or '' if unusable."""
    try:
        p = urlsplit((url or "").strip())
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not p.netloc:
        return ""
    keep = [
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not (k.lower().startswith("utm_") or k.lower() in {"fbclid", "gclid", "ref", "ref_src"})
    ]
    return urlunsplit((p.scheme, p.netloc.lower(), p.path, urlencode(keep), ""))


def href(url: str) -> str:
    """Percent-encode non-ASCII characters so the link is safe in HTML and XML."""
    return quote(url, safe=":/?&=%#@!$'()*+,;~-._[]")


def guess_lang(text: str) -> str:
    bn = sum(1 for c in text if "\u0980" <= c <= "\u09ff")
    letters = sum(1 for c in text if c.isalpha()) or 1
    return "bn" if bn / letters > 0.4 else "en"


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(_INVISIBLE)
    return text.translate(BN_TO_ASCII).lower()


def _stem_bn(tok: str) -> str:
    # Two passes so "সিলিন্ডার" and "সিলিন্ডারের" end up as the same stem.
    for _ in range(2):
        for suf in BN_SUFFIXES:
            if tok.endswith(suf) and len(tok) - len(suf) >= 2:
                tok = tok[: -len(suf)]
                break
        else:
            break
    return tok


def _stem_en(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def tokens(title: str) -> list:
    """Content words of a headline, ready for matching."""
    out = []
    for tok in _TOKEN.findall(_normalize(title)):
        is_bn = "\u0980" <= tok[0] <= "\u09ff"
        if is_bn:
            if tok in BN_STOP:
                continue
            tok = _stem_bn(tok)
            if tok in BN_STOP:
                continue
        else:
            if tok in EN_STOP:
                continue
            tok = _stem_en(tok)
        if len(tok) >= 2:
            out.append(tok)
    return out
