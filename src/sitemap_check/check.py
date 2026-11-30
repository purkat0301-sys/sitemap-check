"""Checks for sitemap.xml and sitemap index files.

Rule groups:

  schema    what the sitemaps.org XSD (sitemap.xsd / siteindex.xsd) enforces
  protocol  limits and URL rules from the sitemaps.org protocol text that the XSD does not express
  site      checks that need robots.txt or the built site folder (see site.py)
  extensions  Google's image, video and news extensions and hreflang links (see extensions.py)
"""

from __future__ import annotations

import datetime as dt
import gzip
import re
from xml.parsers import expat
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .extensions import check_reciprocal, check_url_extensions

NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
MAX_URLS = 50_000
MAX_BYTES = 50 * 1024 * 1024
CHANGEFREQ = {"always", "hourly", "daily", "weekly", "monthly", "yearly", "never"}
URL_CHILDREN = ["loc", "lastmod", "changefreq", "priority"]
INDEX_CHILDREN = ["loc", "lastmod"]
LEVELS = {"error": 0, "warning": 1, "info": 2}

_TZ = r"(?:Z|[+-](?:0\d|1[0-4]):[0-5]\d)"
DATE_RE = re.compile(rf"^(-?\d{{4,}})-(\d{{2}})-(\d{{2}}){_TZ}?$")
DATETIME_RE = re.compile(rf"^(-?\d{{4,}})-(\d{{2}})-(\d{{2}})T(\d{{2}}):(\d{{2}}):(\d{{2}})(\.\d+)?{_TZ}?$")
DECIMAL_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")


@dataclass(frozen=True)
class Issue:
    code: str
    level: str
    where: str
    message: str
    group: str = "schema"
    line: int = 0


@dataclass
class Sitemap:
    kind: str  # "urlset" or "index"
    urls: list[dict] = field(default_factory=list)  # loc, lastmod, line, ...


def read_bytes(raw: bytes) -> bytes:
    """Decompress gzip input."""
    if raw[:2] == b"\x1f\x8b":
        return gzip.decompress(raw)
    return raw


def valid_date(text: str) -> bool:
    m = DATE_RE.match(text)
    if not m:
        return False
    return _ymd_ok(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _ymd_ok(y: int, mo: int, d: int) -> bool:
    if y == 0 or not 1 <= mo <= 12 or d < 1:
        return False
    leap = (y % 4 == 0 and y % 100 != 0) or y % 400 == 0
    days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mo - 1]
    return d <= days


def valid_datetime(text: str) -> bool:
    m = DATETIME_RE.match(text)
    if not m:
        return False
    y, mo, d, h, mi, s = (int(m.group(i)) for i in range(1, 7))
    if not _ymd_ok(y, mo, d) or mi > 59 or s > 59:
        return False
    if h == 24:
        return mi == 0 and s == 0 and not (m.group(7) and m.group(7).strip(".0"))
    return h < 24


def valid_lastmod(text: str) -> bool:
    return valid_date(text) or valid_datetime(text)


def parse_lastmod_date(text: str) -> dt.date | None:
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _local(tag: str) -> tuple[str, str]:
    if tag.startswith("{"):
        ns, _, name = tag[1:].partition("}")
        return ns, name
    return "", tag


class Node:
    """Small element tree with line numbers (the standard ElementTree has none)."""

    __slots__ = ("tag", "text", "children", "line", "attrs")

    def __init__(self, tag: str, line: int, attrs: dict | None = None) -> None:
        self.tag, self.text, self.children, self.line = tag, "", [], line
        self.attrs = attrs or {}

    def __iter__(self):
        return iter(self.children)

    def __len__(self) -> int:
        return len(self.children)


def parse(raw: bytes) -> tuple[Node | None, str]:
    """Parse XML without DTDs or entities. Returns (root, error message)."""
    parser = expat.ParserCreate(namespace_separator="}")
    stack: list[Node] = []
    root: list[Node] = []

    def fix(name: str) -> str:
        return "{" + name if "}" in name else name

    def start(name, attrs):
        node = Node(fix(name), parser.CurrentLineNumber, {fix(k): v for k, v in attrs.items()})
        if stack:
            stack[-1].children.append(node)
        else:
            root.append(node)
        stack.append(node)

    def end(name):
        stack.pop()

    def chars(data):
        if stack:
            stack[-1].text += data


    def forbidden(*args):
        raise ValueError("DOCTYPE and entity declarations are not allowed in a sitemap")

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    parser.StartDoctypeDeclHandler = forbidden
    parser.EntityDeclHandler = forbidden
    try:
        parser.Parse(raw, True)
    except expat.ExpatError as exc:
        return None, f"line {exc.lineno}: {expat.ErrorString(exc.code)}"
    except ValueError as exc:
        return None, str(exc)
    return (root[0] if root else None), ""


def check_bytes(raw: bytes, site_url: str | None = None, today: dt.date | None = None) -> tuple[list[Issue], Sitemap | None]:
    issues: list[Issue] = []

    def add(code, level, where, msg, group="schema", line=0):
        issues.append(Issue(code, level, where, msg, group, line))

    try:
        raw = read_bytes(raw)
    except (OSError, EOFError) as exc:
        add("not-readable", "error", "$", f"cannot decompress: {exc}")
        return issues, None
    if len(raw) > MAX_BYTES:
        add("file-too-large", "error", "$", f"{len(raw):,} bytes uncompressed; the limit is {MAX_BYTES:,}", "protocol")
    root, err = parse(raw)
    if root is None:
        add("xml-not-wellformed", "error", "$", err)
        return issues, None

    def ln(el) -> int:
        return el.line

    ns, name = _local(root.tag)
    if name not in ("urlset", "sitemapindex"):
        add("wrong-root", "error", "$", f"root element is <{name}>; expected <urlset> or <sitemapindex>", line=ln(root))
        return issues, None
    if ns != NS:
        add("wrong-namespace", "error", name, f"namespace is {ns or '(none)'}; expected {NS}", line=ln(root))
    XSI = "http://www.w3.org/2001/XMLSchema-instance"

    def attr_check(el, where):
        for k in el.attrs:
            if not k.startswith("{" + XSI + "}"):
                add("unexpected-attribute", "error", where, f"attribute {k.split('}')[-1]!r} is not allowed here", line=ln(el))

    def text_check(el, where):
        if el.children and el.text.strip():
            add("unexpected-text", "error", where, "text is not allowed between elements", line=ln(el))

    kind = "urlset" if name == "urlset" else "index"
    attr_check(root, name)
    text_check(root, name)
    item_name, children = ("url", URL_CHILDREN) if kind == "urlset" else ("sitemap", INDEX_CHILDREN)
    sm = Sitemap(kind)
    items = []
    for el in root:
        ens, ename = _local(el.tag)
        if ens == NS and ename == item_name:
            items.append(el)
        elif ens in ("", NS):
            add("unexpected-element", "error", name, f"<{ename}> is not allowed here; expected <{item_name}>", line=ln(el))
        # elements of other namespaces are extensions and are allowed
    if not items:
        add("empty", "error", name, f"no <{item_name}> entries", line=ln(root))
    if len(items) > MAX_URLS:
        add("too-many-urls", "error", name, f"{len(items):,} entries; the limit is {MAX_URLS:,}", "protocol", ln(root))

    for i, el in enumerate(items):
        where = f"{item_name}[{i + 1}]"
        attr_check(el, where)
        text_check(el, where)
        got: dict[str, list[Node]] = {}
        order: list[str] = []
        first_ext, ext_reported = None, False
        for ch in el:
            cns, cname = _local(ch.tag)
            if cns not in (NS, "") and first_ext is None:
                first_ext = ch
            if (cns == NS or cns == "") and first_ext is not None and not ext_reported and kind == "urlset" and cname in children:
                add("extension-order", "error", where, f"<{_local(first_ext.tag)[1]}> comes before <{cname}>; extension elements must follow the standard children",
                    "extensions", ln(first_ext))
                ext_reported = True
            if cns == NS or cns == "":
                if cname in children:
                    got.setdefault(cname, []).append(ch)
                    order.append(cname)
                else:
                    add("unexpected-element", "error", where, f"<{cname}> is not allowed inside <{item_name}>", line=ln(ch))
            # other namespaces: extension elements, allowed after the standard ones
        if "loc" not in got:
            add("loc-missing", "error", where, "<loc> is required", line=ln(el))
        for cname, els in got.items():
            if len(els) > 1:
                add("duplicate-element", "error", where, f"<{cname}> appears {len(els)} times", line=ln(els[1]))
        ranks = [children.index(c) for c in order]
        if ranks != sorted(ranks):
            add("element-order", "error", where, f"children must come in the order {', '.join(children)}", line=ln(el))
        rec = {"line": ln(el), "where": where}
        for cname, els in got.items():
            ch = els[0]
            text = (ch.text or "").strip() if len(ch) == 0 else None
            if text is None:
                add("unexpected-element", "error", f"{where}.{cname}", f"<{cname}> must contain text only", line=ln(ch))
                continue
            attr_check(ch, f"{where}.{cname}")
            raw_text = ch.text or ""
            rec[cname] = text
            if cname == "loc":
                if len(text) < 12 or len(text) > 2048:
                    add("loc-length", "error", f"{where}.loc", f"<loc> must be 12 to 2048 characters (is {len(text)})", line=ln(ch))
                if not valid_uri_reference(text):
                    add("loc-not-uri", "error", f"{where}.loc", f"{text[:80]!r} is not a valid URI", line=ln(ch))
                _loc_protocol(add, text, raw_text, f"{where}.loc", ln(ch))
            elif cname == "lastmod":
                if not valid_lastmod(text):
                    add("lastmod-invalid", "error", f"{where}.lastmod", f"{text!r} is not a date (YYYY-MM-DD) or a date-time with seconds (YYYY-MM-DDThh:mm:ssZ)", line=ln(ch))
                elif today is not None:
                    d = parse_lastmod_date(text)
                    if d and d > today + dt.timedelta(days=1):
                        add("lastmod-future", "warning", f"{where}.lastmod", f"{text} is in the future", "protocol", ln(ch))
            elif cname == "changefreq":
                if text not in CHANGEFREQ:
                    add("changefreq-invalid", "error", f"{where}.changefreq", f"{text!r} is not one of {', '.join(sorted(CHANGEFREQ))}", line=ln(ch))
            elif cname == "priority":
                if not DECIMAL_RE.match(text) or not (0 <= float(text) <= 1):
                    add("priority-invalid", "error", f"{where}.priority", f"{text!r} is not a number between 0.0 and 1.0", line=ln(ch))
        if kind == "urlset":
            links = check_url_extensions(add, el, where, rec.get("loc"))
            if links:
                rec["hreflang"] = links
        sm.urls.append(rec)

    if kind == "urlset":
        check_reciprocal(add, sm.urls)
    _cross_checks(add, sm, kind, site_url)
    return issues, sm


_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*$")
_UNSAFE_CHARS = re.compile(r'[<>"{}|\\^`]')
_BAD_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")


def valid_uri_reference(text: str) -> bool:
    """What libxml2's xs:anyURI check rejects: a bad %-escape, or a scheme-looking prefix that is not a scheme.

    It is much looser than RFC 3986 (spaces, braces and pipes pass), so those are reported as protocol issues.
    """
    if _BAD_PERCENT.search(text):
        return False
    first_delim = min((text.find(c) for c in "/?#" if c in text), default=len(text))
    colon = text.find(":", 0, first_delim)
    if colon >= 0 and not _SCHEME.match(text[:colon]):
        return False
    return True


def _loc_protocol(add, text: str, raw_text: str, where: str, line: int) -> None:
    if raw_text != raw_text.strip():
        add("loc-whitespace", "warning", where, "<loc> has leading or trailing whitespace", "protocol", line)
    try:
        parts = urlsplit(text)
    except ValueError:
        add("loc-invalid-url", "error", where, f"cannot parse as a URL: {text[:80]}", "protocol", line)
        return
    if parts.scheme not in ("http", "https"):
        add("loc-not-absolute", "error", where, f"must be a full http(s) URL, got {text[:80]!r}", "protocol", line)
        return
    if not parts.netloc or not parts.hostname:
        add("loc-invalid-url", "error", where, f"URL has no host: {text[:80]}", "protocol", line)
    if re.search(r"\s", text):
        add("loc-invalid-url", "error", where, "URL contains whitespace; percent-encode it", "protocol", line)
    if _UNSAFE_CHARS.search(text):
        add("loc-unescaped-char", "warning", where, "URL has a character that must be percent-encoded", "protocol", line)
    if parts.fragment or "#" in text:
        add("loc-fragment", "warning", where, "URL has a #fragment, which crawlers ignore", "protocol", line)
    if "&amp;" in text:
        add("loc-double-escaped", "warning", where, "URL contains a literal '&amp;'; it was probably escaped twice", "protocol", line)


def _cross_checks(add, sm: Sitemap, kind: str, site_url: str | None) -> None:
    seen: dict[str, int] = {}
    hosts: dict[str, int] = {}
    schemes: set[str] = set()
    for rec in sm.urls:
        loc = rec.get("loc")
        if not loc:
            continue
        key = loc.strip()
        if key in seen:
            add("duplicate-loc", "warning", rec["where"], f"{key[:80]} is already listed at entry {seen[key]}", "protocol", rec["line"])
        else:
            seen[key] = int(rec["where"].split("[")[1].rstrip("]"))
        try:
            p = urlsplit(key)
        except ValueError:
            continue
        if p.hostname:
            hosts.setdefault(p.hostname.lower(), 0)
            hosts[p.hostname.lower()] += 1
            schemes.add(p.scheme)
    expected = None
    if site_url:
        expected = (urlsplit(site_url).hostname or "").lower()
    if kind == "urlset":
        if expected:
            for rec in sm.urls:
                try:
                    p = urlsplit(rec.get("loc", ""))
                except ValueError:
                    continue
                if p.hostname and p.hostname.lower() != expected:
                    add("loc-other-host", "error", rec["where"], f"{p.hostname} is not {expected}; a sitemap may only list URLs of its own site", "protocol", rec["line"])
        elif len(hosts) > 1:
            top = max(hosts, key=hosts.get)
            for rec in sm.urls:
                try:
                    p = urlsplit(rec.get("loc", ""))
                except ValueError:
                    continue
                if p.hostname and p.hostname.lower() != top:
                    add("loc-other-host", "warning", rec["where"], f"{p.hostname} differs from the most common host {top}", "protocol", rec["line"])
        if len(schemes) > 1:
            add("mixed-schemes", "warning", "urlset", "both http and https URLs are listed", "protocol")
    else:
        for rec in sm.urls:
            if rec.get("loc", "").endswith(".xml") is False and not rec.get("loc", "").endswith((".xml.gz", ".txt")) and rec.get("loc"):
                add("index-entry-not-sitemap", "info", rec["where"], "entry does not end in .xml or .xml.gz; is it a sitemap file?", "protocol", rec["line"])
