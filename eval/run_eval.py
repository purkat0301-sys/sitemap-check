"""Agreement of sitemap-check with the sitemaps.org XSD.

The XSDs published by sitemaps.org (sitemap.xsd and siteindex.xsd), checked with
libxml2 through lxml, are the third-party oracle: every valid/invalid label
comes from them. We only compare the `schema` rule group, because the XSD does
not express the other rules. Only aggregate counts are printed; the sitemaps
themselves are never copied into this repository.

  python eval/run_eval.py real      --sitemaps DIR --xsd DIR
  python eval/run_eval.py mutations --sitemaps DIR --xsd DIR
  python eval/run_eval.py fuzz      --sitemaps DIR --xsd DIR [--n N] [--seed S]

Needs lxml (see eval/requirements-eval.txt). Known, deliberate differences are
counted separately: extension elements (image, video, news, xhtml) and DOCTYPE.
"""

from __future__ import annotations

import argparse
import copy
import gzip
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from sitemap_check.check import check_bytes  # noqa: E402

NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


class Oracle:
    def __init__(self, xsd_dir: Path) -> None:
        self.urlset = etree.XMLSchema(etree.parse(str(xsd_dir / "sitemap.xsd")))
        self.index = etree.XMLSchema(etree.parse(str(xsd_dir / "siteindex.xsd")))

    def invalid(self, raw: bytes) -> bool:
        try:
            doc = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
        except etree.XMLSyntaxError:
            return True
        # The XSD demands a schema for extension elements (xhtml:link, image:image, ...) that no
        # one ships, so it rejects valid, widely used sitemaps. Take them out before validating:
        # the verdict is then about the sitemap-namespace content only.
        for el in list(doc.iter()):
            if el is not doc and isinstance(el.tag, str) and etree.QName(el).namespace not in (NS, None):
                el.getparent().remove(el)
        name = etree.QName(doc).localname
        schema = self.index if name == "sitemapindex" else self.urlset
        return not schema.validate(doc)


def ours_invalid(raw: bytes) -> bool:
    return any(i.level == "error" and i.group == "schema" for i in check_bytes(raw)[0])


def load(path: Path) -> bytes:
    raw = path.read_bytes()
    return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw


def small(raw: bytes, n: int = 25) -> bytes:
    """Keep the first n entries of a real sitemap, so mutations stay fast."""
    root = etree.fromstring(raw)
    kids = list(root)
    for k in kids[n:]:
        root.remove(k)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def table(tp, fp, fn, tn) -> str:
    n = tp + fp + fn + tn
    prec = tp / (tp + fp) * 100 if tp + fp else float("nan")
    rec = tp / (tp + fn) * 100 if tp + fn else float("nan")
    return (f"documents: {n}\nboth say invalid: {tp}   both say valid: {tn}\n"
            f"we say invalid, oracle valid (extra): {fp}   we say valid, oracle invalid (missed): {fn}\n"
            f"verdict agreement: {(tp + tn) / n * 100 if n else 0:.2f}%   our precision vs oracle: {prec:.1f}%   recall vs oracle: {rec:.1f}%")


def files(d: Path) -> list[Path]:
    return sorted(p for p in d.iterdir() if p.is_file() and p.suffix in (".xml", ".gz"))


def cmd_real(a, oracle) -> int:
    tp = fp = fn = tn = 0
    for p in files(Path(a.sitemaps)):
        raw = load(p)
        o, m = oracle.invalid(raw), ours_invalid(raw)
        tp += o and m
        fp += (not o) and m
        fn += o and (not m)
        tn += (not o) and (not m)
    print(table(tp, fp, fn, tn))
    return 0


# ---- mutations ---------------------------------------------------------------------------------

def q(tag: str) -> str:
    return f"{{{NS}}}{tag}"


def first_item(root):
    for el in root:
        if isinstance(el.tag, str) and etree.QName(el).localname in ("url", "sitemap"):
            return el
    return None


def child(item, name):
    for c in item:
        if isinstance(c.tag, str) and etree.QName(c).localname == name:
            return c
    return None


def set_child(name, value):
    def f(root):
        it = first_item(root)
        if it is None:
            return False
        c = child(it, name)
        if c is None:
            c = etree.SubElement(it, q(name))
            if name == "loc":
                it.remove(c)
                it.insert(0, c)
            elif name == "lastmod" and child(it, "loc") is not None:
                it.remove(c)
                it.insert(1, c)
        c.text = value
        return True
    return f


def drop_child(name):
    def f(root):
        it = first_item(root)
        c = child(it, name) if it is not None else None
        if c is None:
            return False
        it.remove(c)
        return True
    return f


def only_urlset(fn):
    def f(root):
        return etree.QName(root).localname == "urlset" and fn(root)
    return f


def swap_loc_lastmod(root):
    it = first_item(root)
    loc, lm = (child(it, "loc"), child(it, "lastmod")) if it is not None else (None, None)
    if loc is None or lm is None:
        return False
    it.remove(lm)
    it.insert(0, lm)
    return True


def dup_loc(root):
    it = first_item(root)
    loc = child(it, "loc") if it is not None else None
    if loc is None:
        return False
    it.insert(1, copy.deepcopy(loc))
    return True


def add_unknown(root):
    it = first_item(root)
    if it is None:
        return False
    etree.SubElement(it, q("foo")).text = "x"
    return True


def add_attr(root):
    it = first_item(root)
    if it is None:
        return False
    it.set("id", "7")
    return True


def add_root_attr(root):
    root.set("version", "1")
    return True


def stray_text(root):
    root.text = "hello"
    return True


def empty_root(root):
    for k in list(root):
        root.remove(k)
    return True


def wrong_root_name(root):
    root.tag = q("sitemaps")
    return True


def nested_loc_child(root):
    it = first_item(root)
    loc = child(it, "loc") if it is not None else None
    if loc is None:
        return False
    etree.SubElement(loc, q("b")).text = "x"
    return True


def root_child_unknown(root):
    etree.SubElement(root, q("note")).text = "x"
    return True


LASTMODS = [("lastmod-month-13", "2026-13-01"), ("lastmod-feb-30", "2026-02-30"), ("lastmod-word", "yesterday"), ("lastmod-no-seconds", "2026-11-29T10:00Z"),
            ("lastmod-year-only", "2026"), ("lastmod-year-month", "2026-11"), ("lastmod-no-tz", "2026-11-29T10:00:00"), ("lastmod-24h", "2026-11-29T24:00:00"),
            ("lastmod-24h-1s", "2026-11-29T24:00:01"), ("lastmod-tz-15", "2026-11-29T10:00:00+15:00"), ("lastmod-tz-14", "2026-11-29T10:00:00+14:00"),
            ("lastmod-fraction", "2026-11-29T10:00:00.123Z"), ("lastmod-date-tz", "2026-11-29Z"), ("lastmod-ok-date", "2026-11-29"), ("lastmod-empty", ""),
            ("lastmod-leap-day", "2024-02-29"), ("lastmod-non-leap", "2025-02-29"), ("lastmod-slash", "2026/11/29")]
MUTATIONS = [
    ("loc-short", set_child("loc", "http://a.b")), ("loc-long", set_child("loc", "https://example.com/" + "a" * 2100)), ("loc-ok-long", set_child("loc", "https://example.com/" + "a" * 2000)),
    ("loc-empty", set_child("loc", "")), ("loc-drop", drop_child("loc")),
    ("changefreq-capital", set_child("changefreq", "Daily")), ("changefreq-ok", set_child("changefreq", "weekly")), ("changefreq-bad", set_child("changefreq", "sometimes")), ("changefreq-empty", set_child("changefreq", "")),
    ("priority-high", set_child("priority", "1.5")), ("priority-negative", set_child("priority", "-0.1")), ("priority-word", set_child("priority", "high")), ("priority-ok", set_child("priority", "0.5")),
    ("priority-one", set_child("priority", "1")), ("priority-exp", set_child("priority", "1e-1")), ("priority-spaced", set_child("priority", " 0.7 ")), ("priority-comma", set_child("priority", "0,5")),
    ("priority-dot-leading", set_child("priority", ".5")), ("priority-plus", set_child("priority", "+0.5")),
    ("order-swap", swap_loc_lastmod), ("duplicate-loc", dup_loc), ("unknown-child", add_unknown), ("attribute-on-item", add_attr), ("attribute-on-root", add_root_attr),
    ("stray-text", stray_text), ("empty-root", empty_root), ("wrong-root", wrong_root_name), ("child-inside-loc", nested_loc_child), ("unknown-root-child", root_child_unknown),
] + [(n, set_child("lastmod", v)) for n, v in LASTMODS]

RAW_MUTATIONS = [
    ("no-namespace", lambda b: b.replace(NS.encode(), b"")),
    ("wrong-namespace", lambda b: b.replace(b"/0.9", b"/0.8")),
    ("truncated", lambda b: b[: len(b) // 2]),
    ("unclosed-tag", lambda b: b.replace(b"</loc>", b"</lo>", 1)),
    ("bare-ampersand", lambda b: b.replace(b"<loc>", b"<loc>https://example.com/?a=1&b=2#", 1)),
    ("bom-prefix", lambda b: b"\xef\xbb\xbf" + b),
    ("leading-blank-line", lambda b: b"\n" + b),
    ("comment-inside", lambda b: b.replace(b"<loc>", b"<!-- c --><loc>", 1)),
    ("cdata-loc", lambda b: b.replace(b"<loc>", b"<loc><![CDATA[", 1).replace(b"</loc>", b"]]></loc>", 1)),
    ("whitespace-in-loc", lambda b: b.replace(b"<loc>", b"<loc>\n  ", 1).replace(b"</loc>", b"\n</loc>", 1)),
]


def apply(raw: bytes, mut):
    kind, fn = mut
    if kind in dict(RAW_MUTATIONS):
        out = fn(raw)
        return out if out != raw else None
    try:
        root = etree.fromstring(raw)
    except etree.XMLSyntaxError:
        return None
    if not fn(root):
        return None
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def bases(a) -> list[bytes]:
    out = []
    for p in files(Path(a.sitemaps)):
        try:
            out.append(small(load(p)))
        except etree.XMLSyntaxError:
            continue
    return out


def cmd_mutations(a, oracle) -> int:
    base = bases(a)
    per = defaultdict(lambda: [0, 0, 0, 0])
    tp = fp = fn = tn = 0
    disagree = Counter()
    for kind, fn_ in MUTATIONS + RAW_MUTATIONS:
        for raw in base:
            out = apply(raw, (kind, fn_))
            if out is None:
                continue
            o, m = oracle.invalid(out), ours_invalid(out)
            row = per[kind]
            row[0] += 1
            row[1] += o
            row[2] += m
            row[3] += o == m
            tp += o and m
            fp += (not o) and m
            fn += o and (not m)
            tn += (not o) and (not m)
            if o != m:
                disagree[kind] += 1
    print(f"base documents: {len(base)} (real sitemaps cut to their first 25 entries)")
    print(f"{'mutation':<24}{'n':>4}{'oracle':>8}{'ours':>6}{'agree':>7}")
    for kind, _ in MUTATIONS + RAW_MUTATIONS:
        if kind in per:
            n, o, m, ag = per[kind]
            print(f"{kind:<24}{n:>4}{o:>8}{m:>6}{ag:>7}{'' if ag == n else '  <-- differs'}")
    print()
    print(table(tp, fp, fn, tn))
    return 0


# ---- fuzz --------------------------------------------------------------------------------------

POOL = ["", " ", "x", "0", "1", "0.5", "2026-11-29", "2026-11-29T10:00:00Z", "https://example.com/a", "http://example.com/b", "daily", "never", "Daily", "-1", "1e3", "12345678901234567890", "2026-1-1", "\u00e9", "a" * 3000, "NaN", "true", "T", "+05:30", "https://example.com/a b/c", "https://example.com/%zz/path", "http://", "https://exa mple.com/page", "https://example.com/\u00e9/\u00fc-page", "ftp://example.com/file.xml", "//example.com/path/long", "/relative/path/to/page", "mailto:someone@example.com", "https://example.com/a<b>c", "https://example.com/{id}", "https://example.com/a|b|c", "2026-11-29T10:00:00", "24:00", "9999-12-31", "0000-01-01", "-0001-01-01", "10000-01-01"]
TAGS = ["loc", "lastmod", "changefreq", "priority", "url", "sitemap", "foo", "urlset", "sitemapindex"]


def fuzz_once(rnd: random.Random, raw: bytes) -> bytes:
    root = etree.fromstring(raw)
    elems = [e for e in root.iter() if isinstance(e.tag, str)]
    for _ in range(rnd.choice([1, 1, 2, 3])):
        el = rnd.choice(elems)
        op = rnd.choice(["text", "text", "text", "tag", "drop", "dup", "move", "attr", "ns"])
        try:
            if op == "text":
                el.text = rnd.choice(POOL)
            elif op == "tag":
                el.tag = q(rnd.choice(TAGS))
            elif op == "drop" and el is not root:
                el.getparent().remove(el)
            elif op == "dup" and el is not root:
                p = el.getparent()
                p.insert(rnd.randrange(len(p) + 1), copy.deepcopy(el))
            elif op == "move" and el is not root and len(el.getparent()) > 1:
                p = el.getparent()
                p.remove(el)
                p.insert(rnd.randrange(len(p) + 1), el)
            elif op == "attr":
                el.set(rnd.choice(["id", "lang", "x"]), rnd.choice(POOL[:8]))
            elif op == "ns":
                el.tag = etree.QName(rnd.choice(["urn:other", NS, ""]) or None, etree.QName(el).localname).text
        except (ValueError, TypeError, AttributeError):
            pass
        elems = [e for e in root.iter() if isinstance(e.tag, str)]
    try:
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    except ValueError:
        return raw


def cmd_fuzz(a, oracle) -> int:
    base = bases(a)
    rnd = random.Random(a.seed)
    tp = fp = fn = tn = 0
    extra, missed = Counter(), Counter()
    known = 0
    dump = []
    for _ in range(a.n):
        raw = fuzz_once(rnd, rnd.choice(base))
        issues = check_bytes(raw)[0]
        m = any(i.level == "error" and i.group == "schema" for i in issues)
        o = oracle.invalid(raw)
        tp += o and m
        tn += (not o) and (not m)
        if m and not o:
            fp += 1
            for i in issues:
                if i.level == "error" and i.group == "schema":
                    extra[i.code] += 1
            dump.append(raw)
        if o and not m:
            fn += 1
            dump.append(raw)
    print(f"fuzzed documents: {a.n} (1 to 3 random edits of a real sitemap cut to 25 entries, seed {a.seed})")
    print(table(tp, fp, fn, tn))
    if extra:
        print("our error codes on documents the oracle accepts:", dict(extra.most_common(8)))
    if a.dump:
        Path(a.dump).mkdir(parents=True, exist_ok=True)
        for i, raw in enumerate(dump):
            (Path(a.dump) / f"dis{i}.xml").write_bytes(raw)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("real", "mutations", "fuzz"):
        s = sub.add_parser(name)
        s.add_argument("--sitemaps", required=True)
        s.add_argument("--xsd", required=True)
        if name == "fuzz":
            s.add_argument("--n", type=int, default=3000)
            s.add_argument("--seed", type=int, default=5)
            s.add_argument("--dump")
    a = ap.parse_args()
    oracle = Oracle(Path(a.xsd))
    return {"real": cmd_real, "mutations": cmd_mutations, "fuzz": cmd_fuzz}[a.cmd](a, oracle)


if __name__ == "__main__":
    raise SystemExit(main())
