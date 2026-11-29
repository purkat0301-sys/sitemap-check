# Changelog

Dates are Asia/Shanghai.

## [0.1.0] - 2026-11-29
- `schema` group: what the sitemaps.org XSD enforces (child order, `lastmod` forms, `priority`, `changefreq`, `loc` length and URI syntax, namespaces, unknown elements and attributes).
- `protocol` group: 50,000 URL and 50 MiB limits, absolute http(s) URLs, host of the site, duplicates, fragments, double escaping, future `lastmod`.
- `site` group: robots.txt (RFC 9309 matching), built-site folder (`--root`): missing files, `noindex`, canonical mismatch, pages not in the sitemap.
- Sitemap index files are followed with `--root`; `.xml.gz` is read directly.
- Text, JSON and GitHub annotation output; `--strict`, `--level`, `--ignore`, `--groups`.
- Agreement measurement against the sitemaps.org XSD in docs/EVAL.md.
