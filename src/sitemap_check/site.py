"""Checks that compare a sitemap with robots.txt and with a built site folder."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .check import Issue
from .robots import Robots


class _Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.noindex = False
        self.canonical: str | None = None
        self.done = False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta" and a.get("name", "").lower() in ("robots", "googlebot") and "noindex" in a.get("content", "").lower():
            self.noindex = True
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.canonical = a.get("href", "")

    def handle_endtag(self, tag):
        if tag == "head":
            self.done = True


def page_info(path: Path) -> tuple[bool, str | None]:
    parser = _Head()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False, None
    cut = text.lower().find("</head>")
    parser.feed(text[: cut + 7] if cut >= 0 else text[:20000])
    return parser.noindex, parser.canonical


def url_path(loc: str, base_path: str = "") -> str | None:
    try:
        p = urlsplit(loc)
    except ValueError:
        return None
    path = unquote(p.path) or "/"
    if base_path and base_path != "/":
        bp = base_path.rstrip("/")
        if path == bp or path.startswith(bp + "/"):
            path = path[len(bp):] or "/"
    return path


def resolve(root: Path, path: str) -> Path | None:
    """Map a URL path to a file the way a static host does."""
    rel = path.lstrip("/")
    cands = [root / rel / "index.html"] if path.endswith("/") or rel == "" else [root / rel, root / (rel + ".html"), root / rel / "index.html"]
    base = root.resolve()
    for c in cands:
        try:
            r = c.resolve()
        except OSError:
            continue
        if c.is_file() and base in r.parents:  # never leave the build folder
            return c
    return None


SKIP_PAGES = {"404.html", "500.html", "offline.html"}


def check_robots(urls: list[dict], robots: Robots, agent: str, sitemap_location: str | None) -> list[Issue]:
    issues: list[Issue] = []
    for rec in urls:
        loc = rec.get("loc")
        if not loc:
            continue
        try:
            p = urlsplit(loc)
        except ValueError:
            continue
        target = (p.path or "/") + (("?" + p.query) if p.query else "")
        ok, rule = robots.allowed(target, agent)
        if not ok:
            issues.append(Issue("blocked-by-robots", "error", rec["where"], f"{loc[:90]} is blocked for '{agent}' by robots.txt ({rule})", "site", rec.get("line", 0)))
    if sitemap_location and robots.sitemaps and not any(s.rstrip("/") == sitemap_location.rstrip("/") for s in robots.sitemaps):
        issues.append(Issue("robots-missing-sitemap", "info", "robots.txt", f"robots.txt has Sitemap lines but none is {sitemap_location}", "site"))
    if not robots.sitemaps:
        issues.append(Issue("robots-no-sitemap-line", "info", "robots.txt", "robots.txt has no Sitemap: line, so crawlers must find the sitemap another way", "site"))
    return issues


def check_root(urls: list[dict], root: Path, base_path: str, site_host: str | None) -> list[Issue]:
    issues: list[Issue] = []
    listed: set[Path] = set()
    for rec in urls:
        loc = rec.get("loc")
        if not loc:
            continue
        path = url_path(loc, base_path)
        if path is None:
            continue
        f = resolve(root, path)
        if f is None:
            issues.append(Issue("loc-no-file", "error", rec["where"], f"{loc[:90]} has no file in {root} (looked for {path})", "site", rec.get("line", 0)))
            continue
        listed.add(f.resolve())
        if f.suffix.lower() in (".html", ".htm"):
            noindex, canonical = page_info(f)
            if noindex:
                issues.append(Issue("loc-noindex", "error", rec["where"], f"{loc[:90]} is listed but {f.name} has a noindex robots meta tag", "site", rec.get("line", 0)))
            if canonical:
                cp = url_path(canonical, base_path) if canonical.startswith(("http://", "https://", "/")) else None
                same = cp is not None and cp.rstrip("/") == path.rstrip("/") and (not canonical.startswith("http") or urlsplit(canonical).hostname == urlsplit(loc).hostname)
                if cp is not None and not same:
                    issues.append(Issue("loc-canonical-differs", "warning", rec["where"], f"{loc[:90]} names a different canonical URL: {canonical[:90]}", "site", rec.get("line", 0)))
    for f in sorted(root.rglob("*.html")):
        if f.name in SKIP_PAGES or f.resolve() in listed:
            continue
        if any(part.startswith(".") for part in f.relative_to(root).parts):
            continue
        noindex, _ = page_info(f)
        if noindex:
            continue
        issues.append(Issue("file-not-in-sitemap", "warning", str(f.relative_to(root)), "page is in the build but not in the sitemap", "site"))
    return issues
