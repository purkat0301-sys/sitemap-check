"""Checks for the Google sitemap extensions: image, video, news and hreflang links.

Image, video and news follow the XML Schemas Google publishes for them
(sitemap-image 1.1, sitemap-video 1.1, sitemap-news 0.9): child order, required
and repeated children, value types and attributes. Rules from Google's help
pages that the schemas do not express (for example at most 1,000 images per
URL) are marked as such in the message.

`xhtml:link` (hreflang) has no schema; it is checked against Google's
documented hreflang rules: rel="alternate", a language code or x-default, an
absolute URL, a link back to the page itself, and links that are returned by
the pages they point to (when those pages are in the same file).

Every issue here is in the "extensions" group.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.parse import urlsplit

IMAGE_NS = "http://www.google.com/schemas/sitemap-image/1.1"
VIDEO_NS = "http://www.google.com/schemas/sitemap-video/1.1"
NEWS_NS = "http://www.google.com/schemas/sitemap-news/0.9"
XHTML_NS = "http://www.w3.org/1999/xhtml"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
GROUP = "extensions"
MAX_IMAGES = 1000

Check = Callable[[str], Optional[str]]  # returns a problem description, or None when the value is fine


# ---- value types (XSD built-ins and the facets these schemas use) -----------------------------

def _collapse(v: str) -> str:
    return " ".join(v.split())


def t_string(v: str) -> str | None:
    return None


def t_max_length(n: int) -> Check:
    return lambda v: f"is {len(v)} characters; at most {n} allowed" if len(v) > n else None


def t_any_uri(v: str) -> str | None:
    from .check import valid_uri_reference
    return None if valid_uri_reference(_collapse(v)) else "is not a valid URI"


def t_integer(lo: int | None = None, hi: int | None = None) -> Check:
    def check(v: str) -> str | None:
        s = _collapse(v)
        if not re.fullmatch(r"[+-]?\d+", s):
            return "is not a whole number"
        n = int(s)
        if lo is not None and n < lo:
            return f"must be at least {lo}"
        if hi is not None and n > hi:
            return f"must be at most {hi}"
        return None
    return check


def t_decimal(lo: float, hi: float) -> Check:
    def check(v: str) -> str | None:
        from .check import DECIMAL_RE
        s = _collapse(v)
        if not DECIMAL_RE.match(s):
            return "is not a decimal number"
        return None if lo <= float(s) <= hi else f"must be between {lo:g} and {hi:g}"
    return check


def t_date_or_datetime(v: str) -> str | None:
    from .check import valid_date, valid_datetime
    s = _collapse(v)
    ok = valid_date(s) or valid_datetime(s)
    return None if ok else "is not a date (YYYY-MM-DD) or a date-time with seconds (YYYY-MM-DDThh:mm:ssZ)"


def t_enum(*values: str) -> Check:
    # The enumerations here restrict xsd:string, which keeps whitespace: " yes" is not "yes".
    return lambda v: None if v in values else f"must be one of {', '.join(values)}"


def t_pattern(regex: str, hint: str) -> Check:
    rx = re.compile(regex)
    return lambda v: None if rx.fullmatch(v) else hint


def _xsd_word_char(ch: str) -> bool:
    """XSD's \\w: every character except punctuation, separators and 'other' (so '_' is not a word char)."""
    return unicodedata.category(ch)[0] not in "PZC"


def t_stock_tickers(v: str) -> str | None:
    # (\w+:\w+(, *\w+:\w+){0,4})?  with XSD's definition of \w
    if v == "":
        return None
    hint = "must be up to 5 comma-separated EXCHANGE:SYMBOL pairs"
    parts = v.split(",")
    if len(parts) > 5:
        return hint
    for i, part in enumerate(parts):
        if i:
            part = part.lstrip(" ")
        ex, colon, sym = part.partition(":")
        if not colon or not ex or not sym or not all(map(_xsd_word_char, ex + sym)):
            return hint
    return None


YES_NO = t_enum("yes", "Yes", "YES", "no", "No", "NO")
ALLOW_DENY = t_enum("allow", "deny")


# ---- content models ---------------------------------------------------------------------------

@dataclass
class El:
    name: str
    min: int = 1
    max: Optional[int] = 1  # None = unbounded
    value: Optional[Check] = None  # simple content; None with children = element-only content
    children: list["El"] = field(default_factory=list)
    attrs: dict[str, Check] = field(default_factory=dict)
    required_attrs: tuple[str, ...] = ()


def opt(name, value=t_string, **kw) -> El:
    return El(name, 0, 1, value, **kw)


IMAGE = El("image", children=[
    El("loc", value=t_any_uri), opt("caption"), opt("geo_location"), opt("title"), opt("license", t_any_uri)])

NEWS = El("news", children=[
    El("publication", children=[
        El("name", value=t_string),
        El("language", value=t_pattern(r"zh-cn|zh-tw|[a-z]{2,3}", "must be a lower-case ISO 639 code (2 or 3 letters), zh-cn or zh-tw")),
    ]),
    opt("access", t_enum("Subscription", "Registration")),
    opt("genres", t_pattern(r"(PressRelease|Satire|Blog|OpEd|Opinion|UserGenerated)(, *(PressRelease|Satire|Blog|OpEd|Opinion|UserGenerated))*",
                            "must be a comma-separated list of PressRelease, Satire, Blog, OpEd, Opinion, UserGenerated")),
    El("publication_date", value=t_date_or_datetime),
    El("title", value=t_string),
    opt("keywords"),
    opt("stock_tickers", t_stock_tickers),
])

_COUNTRIES = t_pattern(r"([A-Z]{2}( +[A-Z]{2})*)?", "must be space-separated two-letter upper-case country codes")
_PLATFORMS = t_pattern(r"((web|mobile|tv)( (web|mobile|tv))*)?", "must be a space-separated list of web, mobile, tv")
_DURATION = t_integer(0, 28800)

VIDEO = El("video", children=[
    El("thumbnail_loc", value=t_any_uri),
    El("title", value=t_max_length(100)),
    El("description", value=t_max_length(2048)),
    opt("content_loc", t_any_uri),
    opt("player_loc", t_any_uri, attrs={"allow_embed": YES_NO, "autoplay": t_string}),
    opt("duration", _DURATION),
    opt("expiration_date", t_date_or_datetime),
    opt("rating", t_decimal(0, 5)),
    El("content_segment_loc", 0, None, t_any_uri, attrs={"duration": _DURATION}),
    opt("view_count", t_integer(0)),
    opt("publication_date", t_date_or_datetime),
    El("tag", 0, 32, t_string),
    opt("category", t_max_length(256)),
    opt("family_friendly", YES_NO),
    opt("restriction", _COUNTRIES, attrs={"relationship": ALLOW_DENY}, required_attrs=("relationship",)),
    opt("gallery_loc", t_any_uri, attrs={"title": t_string}),
    El("price", 0, None, t_string, attrs={
        "currency": t_pattern(r"[A-Z]{3}", "must be a three-letter upper-case currency code"),
        "type": t_enum("purchase", "PURCHASE", "rent", "RENT"),
        "resolution": t_enum("sd", "SD", "hd", "HD")}),
    opt("requires_subscription", YES_NO),
    opt("uploader", t_string, attrs={"info": t_any_uri}),
    El("tvshow", 0, 1, children=[
        El("show_title", value=t_string),
        El("video_type", value=t_enum("full", "preview", "clip", "interview", "news", "other")),
        opt("episode_title"),
        opt("season_number", t_integer(1)),
        opt("episode_number", t_integer(1)),
        opt("premier_date", t_date_or_datetime),
    ]),
    opt("platform", _PLATFORMS, attrs={"relationship": ALLOW_DENY}, required_attrs=("relationship",)),
    opt("live", YES_NO),
    El("id", 0, None, t_string, attrs={"type": t_enum("tms:series", "tms:program", "rovi:series", "rovi:program", "freebase", "url")},
       required_attrs=("type",)),
])

TOP = {IMAGE_NS: (IMAGE, "image"), VIDEO_NS: (VIDEO, "video"), NEWS_NS: (NEWS, "news")}


# ---- the checker ------------------------------------------------------------------------------

def _split(tag: str) -> tuple[str, str]:
    if tag.startswith("{"):
        ns, _, name = tag[1:].partition("}")
        return ns, name
    return "", tag


class _Checker:
    def __init__(self, add) -> None:
        self.add = add

    def issue(self, code, level, where, msg, line):
        self.add(code, level, where, msg, GROUP, line)

    def attrs(self, node, spec: El, where: str, prefix: str) -> None:
        names = {}
        for key, val in node.attrs.items():
            ns, name = _split(key)
            if ns == XSI_NS:
                continue
            if ns or name not in spec.attrs:
                self.issue(f"{prefix}-attribute", "error", where, f"attribute {name!r} is not allowed on <{prefix}:{spec.name}>", node.line)
                continue
            names[name] = val
            problem = spec.attrs[name](val)
            if problem:
                self.issue(f"{prefix}-attribute", "error", where, f"{name}={val[:40]!r} {problem}", node.line)
        for name in spec.required_attrs:
            if name not in names:
                self.issue(f"{prefix}-attribute", "error", where, f"<{prefix}:{spec.name}> needs a {name}= attribute", node.line)

    def element(self, node, spec: El, ns: str, where: str, prefix: str) -> None:
        self.attrs(node, spec, where, prefix)
        if spec.value is not None:
            if len(node):
                self.issue(f"{prefix}-structure", "error", where, f"<{prefix}:{spec.name}> must contain text only", node.line)
                return
            problem = spec.value(node.text)
            if problem:
                self.issue(f"{prefix}-value", "error", where, f"{node.text.strip()[:60]!r} {problem}", node.line)
            return
        if node.text.strip():
            self.issue(f"{prefix}-structure", "error", where, "text is not allowed between elements", node.line)
        self.sequence(node, spec, ns, where, prefix)

    def sequence(self, node, spec: El, ns: str, where: str, prefix: str) -> None:
        known = {c.name: i for i, c in enumerate(spec.children)}
        counts = [0] * len(spec.children)
        pos = 0
        for ch in node:
            cns, cname = _split(ch.tag)
            cwhere = f"{where}.{cname}"
            if cns != ns or cname not in known:
                self.issue(f"{prefix}-structure", "error", cwhere, f"<{cname}> is not allowed inside <{prefix}:{spec.name}>", ch.line)
                continue
            i = known[cname]
            if i < pos:
                order = ", ".join(c.name for c in spec.children)
                self.issue(f"{prefix}-order", "error", cwhere, f"<{cname}> is out of order; the order is {order}", ch.line)
            pos = max(pos, i)
            counts[i] += 1
            cspec = spec.children[i]
            if cspec.max is not None and counts[i] == cspec.max + 1:
                self.issue(f"{prefix}-structure", "error", cwhere, f"<{cname}> may appear at most {cspec.max} time(s)", ch.line)
            self.element(ch, cspec, ns, cwhere, prefix)
        for c, n in zip(spec.children, counts):
            if n < c.min:
                self.issue(f"{prefix}-missing", "error", where, f"<{prefix}:{c.name}> is required inside <{prefix}:{spec.name}>", node.line)


HREFLANG_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z]{4})?(-(?:[A-Za-z]{2}|\d{3}))?$")


def check_url_extensions(add, url_node, where: str, loc: str | None) -> list[tuple[str, str, int]]:
    """Check the extension children of one <url>. Returns its hreflang links as (hreflang, href, line)."""
    chk = _Checker(add)
    images = 0
    links: list[tuple[str, str, int]] = []
    for ch in url_node:
        ns, name = _split(ch.tag)
        if ns in TOP:
            spec, prefix = TOP[ns]
            cwhere = f"{where}.{prefix}:{name}"
            if name != spec.name:
                chk.issue(f"{prefix}-structure", "error", cwhere, f"<{prefix}:{name}> is not an element of the {prefix} extension", ch.line)
                continue
            if ns == IMAGE_NS:
                images += 1
                if images == MAX_IMAGES + 1:
                    chk.issue("image-too-many", "error", where, f"more than {MAX_IMAGES:,} <image:image> in one <url> (Google's limit, not in the schema)", ch.line)
            chk.element(ch, spec, ns, cwhere, prefix)
        elif ns == XHTML_NS:
            link = _check_link(chk, ch, f"{where}.xhtml:{name}", name)
            if link:
                links.append(link)
    if links and loc:
        _check_link_set(chk, links, where, loc, url_node.line)
    return links


def _check_link(chk: _Checker, node, where: str, name: str) -> tuple[str, str, int] | None:
    if name != "link":
        chk.issue("hreflang-structure", "warning", where, f"<xhtml:{name}> is not used in sitemaps; only <xhtml:link>", node.line)
        return None
    a = {(_split(k)[1] if _split(k)[0] == "" else k): v for k, v in node.attrs.items()}
    rel, lang, href = a.get("rel"), a.get("hreflang"), a.get("href")
    if rel != "alternate":
        chk.issue("hreflang-rel", "error", where, f'rel must be "alternate" (is {rel!r})', node.line)
    if not lang:
        chk.issue("hreflang-missing", "error", where, "hreflang= attribute is missing", node.line)
    elif lang.lower() != "x-default" and not HREFLANG_RE.match(lang):
        hint = " (use '-', not '_')" if "_" in lang else ""
        chk.issue("hreflang-code", "error", where, f"{lang!r} is not a language code like en, en-GB, zh-Hant or x-default{hint}", node.line)
    if not href:
        chk.issue("hreflang-missing", "error", where, "href= attribute is missing", node.line)
        return None
    try:
        parts = urlsplit(href.strip())
    except ValueError:
        parts = None
    if parts is None or parts.scheme not in ("http", "https") or not parts.hostname:
        chk.issue("hreflang-href", "error", where, f"href must be a full http(s) URL, got {href[:80]!r}", node.line)
        return None
    if not lang or rel != "alternate":
        return None
    return lang, href.strip(), node.line


def _check_link_set(chk: _Checker, links, where: str, loc: str, line: int) -> None:
    seen: dict[str, str] = {}
    for lang, href, ln in links:
        key = lang.lower()
        if key in seen and seen[key] != href:
            chk.issue("hreflang-duplicate", "error", where, f"hreflang {lang} points to two URLs", ln)
        seen.setdefault(key, href)
    if loc not in {href for _, href, _ in links}:
        chk.issue("hreflang-no-self", "warning", where, "the alternates do not include this page itself; Google asks for a link to every version, including this one", line)


def check_reciprocal(add, records: list[dict]) -> None:
    """Pages in this file that a <url> lists as alternates should list that <url> back."""
    chk = _Checker(add)
    by_loc = {r["loc"]: r for r in records if r.get("loc") and r.get("hreflang")}
    for rec in by_loc.values():
        for lang, href, ln in rec["hreflang"]:
            other = by_loc.get(href)
            if other is None or href == rec["loc"]:
                continue
            if rec["loc"] not in {h for _, h, _ in other["hreflang"]}:
                chk.issue("hreflang-not-reciprocal", "warning", rec["where"],
                          f"links to {href[:70]} ({lang}), but that entry does not link back", ln)
