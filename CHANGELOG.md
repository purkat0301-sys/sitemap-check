# Changelog

Dates are Asia/Shanghai.

## [0.2.0] - 2026-11-30
- New `extensions` rule group. Image, video and news extensions are checked against Google's own XML Schemas: required children, child order, repeats, value types and attributes (`image-*`, `video-*`, `news-*` codes). `image-too-many` flags more than 1,000 images in one URL (Google help text).
- hreflang `xhtml:link`: `rel="alternate"`, language code or `x-default`, full URL, duplicate codes, a link to the page itself, and links not returned by the page they point to when it is in the same file.
- `extension-order`: an extension element before `<lastmod>`, `<changefreq>` or `<priority>` (the sitemaps.org schema requires extensions last).
- `eval/run_eval_extensions.py` and section 4 of docs/EVAL.md: agreement with Google's schemas on 10 real sitemaps and 10,000 generated documents.
- `examples/extensions.xml`, checked in CI. 40 new tests (160 in total).
- Fixed: docs/EVAL.md said nobody ships a schema for `image:image`; Google does, it is just not part of the sitemaps.org schema set.

## [0.1.0] - 2026-11-29
- `schema` group: what the sitemaps.org XSD enforces (child order, `lastmod` forms, `priority`, `changefreq`, `loc` length and URI syntax, namespaces, unknown elements and attributes).
- `protocol` group: 50,000 URL and 50 MiB limits, absolute http(s) URLs, host of the site, duplicates, fragments, double escaping, future `lastmod`.
- `site` group: robots.txt (RFC 9309 matching), built-site folder (`--root`): missing files, `noindex`, canonical mismatch, pages not in the sitemap.
- Sitemap index files are followed with `--root`; `.xml.gz` is read directly.
- Text, JSON and GitHub annotation output; `--strict`, `--level`, `--ignore`, `--groups`.
- Agreement measurement against the sitemaps.org XSD in docs/EVAL.md.
