"""Command line: sitemap-check sitemap.xml [--robots FILE] [--root DIR]"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__
from .check import LEVELS, Issue, check_bytes
from .robots import parse as parse_robots
from .site import check_robots, check_root, resolve, url_path

COLORS = {"error": "31", "warning": "33", "info": "36"}
GROUPS = ("schema", "protocol", "site", "extensions")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sitemap-check", description="Offline checks for sitemap.xml and sitemap index files.")
    p.add_argument("sitemaps", nargs="+", type=Path, help="sitemap.xml, sitemap.xml.gz or sitemap index files")
    p.add_argument("--site-url", metavar="URL", help="the site's address, for example https://example.com; every <loc> must be on its host")
    p.add_argument("--robots", type=Path, metavar="FILE", help="robots.txt to compare with (URLs blocked there are reported)")
    p.add_argument("--agent", default="*", help="user agent to test against robots.txt (default: *)")
    p.add_argument("--root", type=Path, metavar="DIR", help="built site folder: every <loc> must map to a file, listed pages must not be noindex, and pages missing from the sitemap are reported; index files are followed")
    p.add_argument("--base-path", default="", help="path the site is served under, for example /docs (default: taken from --site-url)")
    p.add_argument("--today", metavar="YYYY-MM-DD", help="date used for the lastmod-in-the-future check (default: not checked)")
    p.add_argument("--groups", default=",".join(GROUPS), help="comma-separated rule groups: schema, protocol, site, extensions (default: all)")
    p.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    p.add_argument("--level", choices=list(LEVELS), default="warning", help="lowest level to show (default: warning)")
    p.add_argument("--ignore", default="", help="comma-separated rule codes to skip")
    p.add_argument("--format", choices=["text", "json", "github"], default="text")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def run_one(path: Path, args, base_path: str, robots, seen: set[Path]) -> list[tuple[str, list[Issue]]]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return [(str(path), [Issue("not-readable", "error", "$", str(exc))])]
    today = dt.date.fromisoformat(args.today) if args.today else None
    issues, sm = check_bytes(raw, args.site_url, today)
    out = [(str(path), issues)]
    if sm is None:
        return out
    if sm.kind == "urlset":
        if robots is not None:
            loc = args.site_url.rstrip("/") + "/" + path.name if args.site_url else None
            issues += check_robots(sm.urls, robots, args.agent, loc)
        if args.root is not None:
            issues += check_root(sm.urls, args.root, base_path, urlsplit(args.site_url).hostname if args.site_url else None)
    elif args.root is not None:
        for rec in sm.urls:
            loc = rec.get("loc")
            p = url_path(loc, base_path) if loc else None
            f = resolve(args.root, p) if p else None
            if f is None:
                if loc:
                    issues.append(Issue("loc-no-file", "error", rec["where"], f"{loc[:90]} has no file in {args.root}", "site", rec.get("line", 0)))
                continue
            if f.resolve() not in seen:
                seen.add(f.resolve())
                out += run_one(f, args, base_path, robots, seen)
    return out


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    groups = {g.strip() for g in args.groups.split(",") if g.strip()}
    if groups - set(GROUPS):
        print(f"unknown group(s): {', '.join(sorted(groups - set(GROUPS)))}", file=sys.stderr)
        return 2
    base_path = args.base_path or (urlsplit(args.site_url).path if args.site_url else "")
    robots = None
    if args.robots:
        try:
            robots = parse_robots(args.robots.read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            print(f"cannot read {args.robots}: {exc}", file=sys.stderr)
            return 2
    missing = [p for p in args.sitemaps if not p.is_file()]
    for p in missing:
        print(f"not found: {p}", file=sys.stderr)
    if missing:
        return 2
    ignore = {c.strip() for c in args.ignore.split(",") if c.strip()}
    results: list[tuple[str, list[Issue]]] = []
    seen: set[Path] = {p.resolve() for p in args.sitemaps}
    for p in args.sitemaps:
        results += run_one(p, args, base_path, robots, seen)
    results = [(f, [i for i in iss if i.group in groups and i.code not in ignore]) for f, iss in results]
    shown_level = LEVELS[args.level]
    counts = {"error": 0, "warning": 0, "info": 0}
    for _, iss in results:
        for i in iss:
            counts[i.level] += 1
    if args.format == "json":
        print(json.dumps([{"file": f, "issues": [i.__dict__ for i in iss if LEVELS[i.level] <= shown_level]} for f, iss in results], indent=2))
    else:
        tty = sys.stdout.isatty()
        for f, iss in results:
            shown = [i for i in iss if LEVELS[i.level] <= shown_level]
            for i in shown:
                loc = f"{f}:{i.line}" if i.line else f
                if args.format == "github":
                    print(f"::{'notice' if i.level == 'info' else i.level} file={f},line={i.line or 1},title={i.code}::{i.where}: {i.message}")
                else:
                    tag = f"\033[{COLORS[i.level]}m{i.level:<7}\033[0m" if tty else f"{i.level:<7}"
                    print(f"{loc}: {tag} {i.code:<22} {i.where}: {i.message}")
            if not shown and args.format == "text":
                print(f"{f}: ok")
        if args.format == "text":
            print(f"{len(results)} file(s): {counts['error']} error(s), {counts['warning']} warning(s), {counts['info']} info")
    return 1 if counts["error"] or (args.strict and counts["warning"]) else 0
