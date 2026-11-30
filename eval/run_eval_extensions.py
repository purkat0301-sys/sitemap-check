"""Agreement of the `extensions` rule group with Google's own XML Schemas.

Oracle: the XSDs Google publishes for the image (1.1), video (1.1) and news (0.9)
sitemap extensions, checked with libxml2 through lxml. Each extension element
that is a direct child of <url> is validated on its own against the schema of
its namespace, which is what a validating parser does for the sitemap schema's
<xsd:any processContents="strict">. Every valid/invalid label comes from those
schemas, none from us. hreflang (xhtml:link) has no schema, so it is not measured.

  python eval/run_eval_extensions.py real --sitemaps DIR --xsd DIR
  python eval/run_eval_extensions.py fuzz --xsd DIR [--n N] [--seed S] [--dump DIR]

DIR for --xsd holds sitemap-image.xsd, sitemap-video.xsd and sitemap-news.xsd,
downloaded from https://www.google.com/schemas/... (not copied into this repo).
"""

from __future__ import annotations

import argparse
import copy
import gzip
import random
import sys
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from sitemap_check.check import check_bytes  # noqa: E402

NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
IMG = "http://www.google.com/schemas/sitemap-image/1.1"
VID = "http://www.google.com/schemas/sitemap-video/1.1"
NEWS = "http://www.google.com/schemas/sitemap-news/0.9"
FILES = {IMG: "sitemap-image.xsd", VID: "sitemap-video.xsd", NEWS: "sitemap-news.xsd"}
PREFIX = {IMG: "image", VID: "video", NEWS: "news"}
PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)


class Oracle:
    def __init__(self, xsd_dir: Path) -> None:
        self.schemas = {ns: etree.XMLSchema(etree.parse(str(xsd_dir / f))) for ns, f in FILES.items()}

    def invalid(self, raw: bytes) -> bool:
        doc = etree.fromstring(raw, PARSER)
        for url in doc:
            for el in url:
                if not isinstance(el.tag, str):
                    continue
                ns = etree.QName(el).namespace
                if ns in self.schemas and not self.schemas[ns].validate(etree.ElementTree(copy.deepcopy(el))):
                    return True
        return False


def ours_invalid(raw: bytes) -> bool:
    issues, _ = check_bytes(raw)
    return any(i.level == "error" and i.group == "extensions" and i.code.split("-")[0] in ("image", "video", "news")
               and i.code != "image-too-many" for i in issues)


def table(tp, fp, fn, tn) -> str:
    n = tp + fp + fn + tn
    prec = tp / (tp + fp) * 100 if tp + fp else float("nan")
    rec = tp / (tp + fn) * 100 if tp + fn else float("nan")
    return (f"documents: {n}\nboth say invalid: {tp}   both say valid: {tn}\n"
            f"we say invalid, oracle valid (extra): {fp}   we say valid, oracle invalid (missed): {fn}\n"
            f"verdict agreement: {(tp + tn) / n * 100 if n else 0:.2f}%   our precision vs oracle: {prec:.1f}%   recall vs oracle: {rec:.1f}%")


def score(docs, oracle, dump=None):
    tp = fp = fn = tn = 0
    bad = []
    for raw in docs:
        o, m = oracle.invalid(raw), ours_invalid(raw)
        tp += o and m
        fp += (not o) and m
        fn += o and (not m)
        tn += (not o) and (not m)
        if o != m:
            bad.append(raw)
    if dump and bad:
        Path(dump).mkdir(parents=True, exist_ok=True)
        for i, raw in enumerate(bad):
            (Path(dump) / f"dis{i}.xml").write_bytes(raw)
    return table(tp, fp, fn, tn)


def cmd_real(a, oracle) -> int:
    docs, skipped = [], 0
    for p in sorted(Path(a.sitemaps).iterdir()):
        raw = p.read_bytes()
        raw = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        try:
            root = etree.fromstring(raw, PARSER)
        except etree.XMLSyntaxError:
            skipped += 1
            continue
        if etree.QName(root).localname != "urlset" or not any(
                isinstance(e.tag, str) and etree.QName(e).namespace in FILES for u in root for e in u):
            skipped += 1
            continue
        docs.append(raw)
    print(f"files with image, video or news elements: {len(docs)} (skipped {skipped} without)")
    print(score(docs, oracle))
    return 0


# ---- generator -----------------------------------------------------------------------------------

URIS = ["https://example.com/a.jpg", "http://example.com/x?y=1&z=2", "", "relative/path.png", "https://example.com/%zz",
        "2026-11-29T10:00:00Z", "https://exa mple.com/s p", " https://example.com/pad ", "mailto:x", "x:y"]
STRINGS = ["", "hello", " padded ", "x" * 100, "x" * 101, "x" * 256, "x" * 257, "x" * 2048, "x" * 2049, "ünï", "a\nb"]
INTS = ["0", "1", "5", "28800", "28801", "-1", "+5", "-0", "1.0", " 7 ", "1e3", "", "abc", "00012"]
DECIMALS = ["0", "5", "5.0", "5.01", "-0.1", "4.2", ".5", "3.", "1e0", " 2 ", "", "NaN"]
DATES = ["2026-11-29", "2026-11-29T10:00:00Z", "2026-11-29T10:00:00+08:00", "2026-11-29T10:00Z", "2026-02-30",
         "2026-11-29T24:00:00", "2026-11-29Z", "29.11.2026", "", " 2026-11-29 ", "2026-11-29T10:00:00.5-05:00"]
YESNO = ["yes", "Yes", "YES", "no", "NO", "true", " yes", "y", ""]
COUNTRIES = ["KZ", "KZ CN", "KZ  CN", "kz", "KZ,CN", "", "KAZ", " KZ"]
PLATFORMS = ["web", "web mobile", "web  mobile", "tv", "desktop", "", "Web"]
LANGS = ["en", "zh-cn", "zh-tw", "kaz", "EN", "en-us", "e", "engl", ""]
GENRES = ["Blog", "Blog, OpEd", "Blog,OpEd", "blog", "PressRelease, Satire, UserGenerated", "", "Blog OpEd"]
TICKERS = ["", "NASDAQ:A", "NASDAQ:A, NYSE:B", "A:1,B:2,C:3,D:4,E:5", "A:1,B:2,C:3,D:4,E:5,F:6", "A_B:C", "AB", "TSE:七",
           "A:B;C:D", "A$:B"]
ACCESS = ["Subscription", "Registration", "subscription", "Free", ""]
CURRENCY = ["EUR", "eur", "EURO", ""]
VTYPES = ["full", "preview", "clip", "interview", "news", "other", "Full", ""]

IMAGE_KIDS = [("loc", URIS), ("caption", STRINGS), ("geo_location", STRINGS), ("title", STRINGS), ("license", URIS)]
NEWS_KIDS = [("publication", None), ("access", ACCESS), ("genres", GENRES), ("publication_date", DATES),
             ("title", STRINGS), ("keywords", STRINGS), ("stock_tickers", TICKERS)]
PUB_KIDS = [("name", STRINGS), ("language", LANGS)]
VIDEO_KIDS = [("thumbnail_loc", URIS), ("title", STRINGS), ("description", STRINGS), ("content_loc", URIS),
              ("player_loc", URIS), ("duration", INTS), ("expiration_date", DATES), ("rating", DECIMALS),
              ("content_segment_loc", URIS), ("view_count", INTS), ("publication_date", DATES), ("tag", STRINGS),
              ("category", STRINGS), ("family_friendly", YESNO), ("restriction", COUNTRIES), ("gallery_loc", URIS),
              ("price", STRINGS), ("requires_subscription", YESNO), ("uploader", STRINGS), ("tvshow", None),
              ("platform", PLATFORMS), ("live", YESNO), ("id", STRINGS)]
TV_KIDS = [("show_title", STRINGS), ("video_type", VTYPES), ("episode_title", STRINGS), ("season_number", INTS),
           ("episode_number", INTS), ("premier_date", DATES)]
ATTRS = {"player_loc": [("allow_embed", YESNO), ("autoplay", STRINGS)], "restriction": [("relationship", ["allow", "deny", "Allow", ""])],
         "platform": [("relationship", ["allow", "deny", "both"])], "price": [("currency", CURRENCY), ("type", ["rent", "RENT", "Rent", "buy"]),
         ("resolution", ["hd", "SD", "4k"])], "id": [("type", ["url", "freebase", "tms:series", "imdb"])],
         "content_segment_loc": [("duration", INTS)], "gallery_loc": [("title", STRINGS)], "uploader": [("info", URIS)]}
REQUIRED_ATTRS = {"restriction": "relationship", "platform": "relationship", "id": "type"}
GOOD = {"loc": "https://example.com/a.jpg", "thumbnail_loc": "https://example.com/t.jpg", "content_loc": "https://example.com/v.mp4",
        "player_loc": "https://example.com/p", "title": "A title", "description": "A description", "name": "Example Times",
        "language": "en", "publication_date": "2026-11-29", "show_title": "Show", "video_type": "clip",
        "restriction": "KZ", "platform": "web", "id": "https://example.com/id", "duration": "60",
        "caption": "c", "geo_location": "Almaty", "license": "https://example.com/l", "access": "Subscription",
        "genres": "Blog", "keywords": "a, b", "stock_tickers": "NASDAQ:A", "expiration_date": "2027-01-01",
        "rating": "4.5", "content_segment_loc": "https://example.com/s", "view_count": "10", "tag": "t",
        "category": "c", "family_friendly": "yes", "gallery_loc": "https://example.com/g", "price": "1.99",
        "requires_subscription": "no", "uploader": "u", "live": "no", "episode_title": "e", "season_number": "1",
        "episode_number": "2", "premier_date": "2026-01-01"}


def build(rnd, ns, kids, pfx, full):
    el = etree.Element(f"{{{ns}}}{pfx}")
    for name, pool in kids:
        required = name in ("loc", "thumbnail_loc", "title", "description", "publication", "name", "language",
                            "publication_date", "show_title", "video_type")
        if not required and not (full and rnd.random() < 0.35):
            continue
        ch = etree.SubElement(el, f"{{{ns}}}{name}")
        if name == "publication":
            for n2, _p in PUB_KIDS:
                etree.SubElement(ch, f"{{{ns}}}{n2}").text = GOOD[n2]
        elif name == "tvshow":
            for n2, _p in TV_KIDS[:2]:
                etree.SubElement(ch, f"{{{ns}}}{n2}").text = GOOD[n2]
        else:
            ch.text = GOOD.get(name, "ok")
            if name in REQUIRED_ATTRS:
                ch.set(REQUIRED_ATTRS[name], ATTRS[name][0][1][0])
    return el


def pools(ns):
    return {IMG: IMAGE_KIDS, VID: VIDEO_KIDS + TV_KIDS, NEWS: NEWS_KIDS + PUB_KIDS}[ns]


def edit(rnd, el, ns):
    nodes = [n for n in el.iter() if isinstance(n.tag, str)]
    node = rnd.choice(nodes)
    name = etree.QName(node).localname
    pool = dict(pools(ns))
    op = rnd.randrange(9)
    parent = node.getparent()
    if op == 0 and name in pool and pool[name]:  # new value
        node.text = rnd.choice(pool[name])
    elif op == 1 and parent is not None:  # delete
        parent.remove(node)
    elif op == 2 and parent is not None:  # duplicate
        parent.insert(parent.index(node), copy.deepcopy(node))
    elif op == 3 and parent is not None and len(parent) > 1:  # move
        parent.remove(node)
        parent.insert(rnd.randrange(len(parent) + 1), node)
    elif op == 4:  # attribute
        if name in ATTRS and rnd.random() < 0.8:
            an, ap = rnd.choice(ATTRS[name])
            node.set(an, rnd.choice(ap))
        else:
            node.set(rnd.choice(["size", "lang", "type"]), "1")
    elif op == 5:  # remove attributes
        node.attrib.clear()
    elif op == 6:  # unknown or renamed child
        n2 = rnd.choice(["width", "picture", "loc", "tag", "name", "video"])
        etree.SubElement(node, f"{{{ns}}}{n2}").text = "x"
    elif op == 7 and len(node):  # text between child elements
        node.text = rnd.choice(["text", "  ", "\n"])
    elif op == 8:  # add an optional child with an edge value
        n2, p2 = rnd.choice(pools(ns))
        if p2:
            etree.SubElement(node if len(node) or node is el else el, f"{{{ns}}}{n2}").text = rnd.choice(p2)


def fuzz_doc(rnd) -> bytes:
    root = etree.Element(f"{{{NS}}}urlset", nsmap={None: NS, "image": IMG, "video": VID, "news": NEWS})
    for i in range(rnd.randint(1, 3)):
        url = etree.SubElement(root, f"{{{NS}}}url")
        etree.SubElement(url, f"{{{NS}}}loc").text = f"https://example.com/p{i}"
        for _ in range(rnd.randint(1, 2)):
            ns = rnd.choice([IMG, VID, NEWS])
            kids = {IMG: IMAGE_KIDS, VID: VIDEO_KIDS, NEWS: NEWS_KIDS}[ns]
            el = build(rnd, ns, kids, PREFIX[ns], full=rnd.random() < 0.6)
            for _ in range(rnd.choice([0, 0, 1, 1, 2, 3])):
                edit(rnd, el, ns)
            url.append(el)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def cmd_fuzz(a, oracle) -> int:
    rnd = random.Random(a.seed)
    docs = [fuzz_doc(rnd) for _ in range(a.n)]
    print(f"generated documents: {a.n} (image, video and news elements with 0 to 3 random edits, seed {a.seed})")
    print(score(docs, oracle, a.dump))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("real")
    r.add_argument("--sitemaps", required=True)
    r.add_argument("--xsd", required=True)
    f = sub.add_parser("fuzz")
    f.add_argument("--xsd", required=True)
    f.add_argument("--n", type=int, default=3000)
    f.add_argument("--seed", type=int, default=21)
    f.add_argument("--dump")
    a = ap.parse_args()
    oracle = Oracle(Path(a.xsd))
    return {"real": cmd_real, "fuzz": cmd_fuzz}[a.cmd](a, oracle)


if __name__ == "__main__":
    raise SystemExit(main())
