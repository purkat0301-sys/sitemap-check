> **Shipping a static site? Check the sitemap before the crawler does.**
> sitemap-check validates `sitemap.xml` (and sitemap index and `.xml.gz` files) offline, and compares it with your robots.txt and your built site folder: listed pages that do not exist, pages marked `noindex`, URLs blocked by robots.txt. Zero dependencies, exit code for CI.

<div align="center">

# sitemap-check

**Offline sitemap.xml checks for CI.**

[![CI](https://github.com/purkat0301-sys/sitemap-check/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/sitemap-check/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

<img src="docs/site.svg" alt="sitemap-check reporting a blocked URL, a noindex page, a canonical mismatch, a missing file and a page missing from the sitemap" width="900">

<sub>Real output on the made-up site in <a href="examples">examples/</a>, made with <a href="https://github.com/purkat0301-sys/readme-shots">readme-shots</a>.</sub>

</div>

---

## Why

A sitemap that is wrong fails quietly: a search engine ignores a file it cannot parse, a `lastmod` in the wrong format, or URLs it is not allowed to fetch, and you find out weeks later in a console report. Most validators are websites you paste a URL into. This one runs on the file you are about to deploy, before you deploy it, and it also looks at the things around the file: robots.txt and the pages in your build.

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/sitemap-check

sitemap-check public/sitemap.xml
sitemap-check public/sitemap-index.xml --site-url https://example.com --root public --robots public/robots.txt
sitemap-check sitemap.xml.gz --strict
```

With `--root`, a sitemap index is followed: every child file it names is checked too, and a child that does not exist is reported.

## What it checks

Rules come in three groups (`--groups schema,protocol,site`):

| Group | What | Rule codes |
|---|---|---|
| `schema` | What the sitemaps.org XML Schema enforces | `xml-not-wellformed`, `wrong-root`, `wrong-namespace`, `loc-missing`, `element-order`, `unexpected-element`, `unexpected-attribute`, `lastmod-invalid`, `priority-invalid`, `changefreq-invalid`, `loc-length`, `loc-not-uri` |
| `protocol` | Limits and URL rules from the protocol text that the schema does not express | `too-many-urls` (50,000), `file-too-large` (50 MiB), `loc-not-absolute`, `loc-invalid-url`, `loc-other-host`, `duplicate-loc`, `mixed-schemes`, `loc-fragment`, `loc-double-escaped`, `loc-unescaped-char`, `lastmod-future` (with `--today`) |
| `site` | Needs robots.txt or the built folder | `blocked-by-robots`, `loc-no-file`, `loc-noindex`, `loc-canonical-differs`, `file-not-in-sitemap` |

Notes on how it behaves:

- `lastmod` must be a date (`2026-11-20`) or a date-time **with seconds** (`2026-11-20T09:30:00+00:00`); `2026-11-20T09:30Z` is rejected by the schema.
- Extension elements such as `xhtml:link` (hreflang), `image:image` and `news:news` are allowed and not checked.
- robots.txt matching follows RFC 9309: the longest matching rule wins, `*` and `$` are supported, and a bot-specific group replaces the `*` group (`--agent`).
- `--root` maps a URL to a file the way a static host does (`/about` to `about.html` or `about/index.html`) and never leaves the folder; use `--base-path /docs` when the site is served under a path.
- XML is read with DOCTYPE and entities refused, so a hostile file cannot expand into memory.

Options: `--site-url`, `--robots`, `--agent`, `--root`, `--base-path`, `--today`, `--strict`, `--level error|warning|info`, `--ignore code,code`, `--groups`, `--format text|json|github`. Exit codes: `0` clean, `1` errors (or warnings with `--strict`), `2` unreadable input.

<div align="center"><img src="docs/broken.svg" alt="sitemap-check listing schema and protocol errors for a broken example sitemap" width="900"></div>

## Use it in CI

```yaml
- run: pip install git+https://github.com/purkat0301-sys/sitemap-check
- run: sitemap-check public/sitemap.xml --site-url https://example.com --root public --robots public/robots.txt --format github
```

## What was measured

[docs/EVAL.md](docs/EVAL.md) has the numbers. The official sitemaps.org XML Schema, run through libxml2, is the oracle for the `schema` group: every "should this be valid" label comes from it, none from us.

- **16 real sitemaps** from public documentation sites: 100% agreement (1 invalid, 15 valid). The invalid one is a real site whose entries are out of the schema's child order.
- **901 mechanical mutations** of those files (57 kinds of change, several of them harmless controls): 100% agreement.
- **Random edits**: five batches of 3,000 to 10,000 edited sitemaps were used while fixing the rules and found real gaps (a missing URI-syntax rule; the schema's looser-than-expected `anyURI` check). The last batch, **10,000 documents run once after the final change, had 0 disagreements**. Batches used to find bugs are listed in the EVAL file.
- 120 unit tests, on Python 3.10 to 3.13.

## Limits

- Only the `schema` group is compared with an oracle. The `protocol` and `site` groups (limits, host and duplicate checks, robots.txt matching, folder mapping) follow the protocol text and RFC 9309 and are covered by unit tests only.
- The schema's strict rule for extension elements rejects valid sitemaps, so the measurement removes extension elements before asking the oracle (see EVAL.md). This tool allows them without checking them; it does not validate hreflang, image, video or news data.
- Offline only: it does not fetch the URLs, follow redirects, check status codes, or fetch robots.txt for you.
- The `--root` mapping is a model of a static host. Servers with rewrite rules, trailing-slash redirects or a different index file name can differ.
- `noindex` is detected in `<meta name="robots">` and `<meta name="googlebot">` in the page head only, not in `X-Robots-Tag` headers.

## Compared with other options

- Google Search Console and the sitemap validator websites check what a crawler can fetch from your live site, which this tool cannot. Use them after you deploy.
- A GitHub search on 2026-11-29 for "sitemap validator" found small projects (mostly scripts that fetch each URL, or a browser page) and test-framework helpers; none was run. We did not find an offline checker that compares the sitemap with robots.txt and a build folder.

## Develop

```bash
python -m pip install -r requirements-dev.txt -e .
python -m pytest
```

`eval/` contains the agreement measurement; it needs `lxml` (`eval/requirements-eval.txt`), the schema files and a set of real sitemaps, none of which are in this repository. Dependencies are pinned, and the workflow actions are pinned to commit SHAs. Plan: [ROADMAP.md](ROADMAP.md). Changes: [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE). The rules are written from the public sitemaps.org protocol and RFC 9309; no third-party code is included.
