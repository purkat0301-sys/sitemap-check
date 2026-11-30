# What was measured

Run on 2026-11-29 with `eval/run_eval.py`. The oracle is the **official sitemaps.org XML Schema** (`sitemap.xsd` and `siteindex.xsd`), validated with libxml2 through `lxml` 6.2.0.
Every "should this be valid" label below comes from the schema, none from us. The schema files and the real sitemaps are not in this repository; only counts are published.

Only the `schema` rule group is compared. The `protocol` and `site` groups (limits, URL rules, robots.txt, the built-site checks) have no oracle and are covered by unit tests only.

## How the oracle is used, and two adjustments

1. The schema demands a schema for every extension element. No schema exists for `xhtml:link`, and the sitemaps.org schema set does not include Google's image, video and news schemas, so libxml2 rejects widely used, valid sitemaps. Before validating, the oracle step removes elements outside the sitemap namespace. The verdict is then about the sitemap-namespace content only. (The first run, without this step, showed 62.5% agreement on the real files for exactly this reason.)
2. libxml2's `xs:anyURI` check is much looser than RFC 3986: it accepts spaces, braces and pipes, and rejects a bad `%`-escape or a scheme-looking prefix that is not a scheme (a `<loc>` of `2026-11-29T10:00:00Z` fails). The tool matches that in the `schema` group (`loc-not-uri`) and reports spaces and unsafe characters as `protocol` findings instead.

## 1. Real sitemaps

Eight sitemap files from public documentation sites (MDN, Docker docs, Kubernetes, Node.js, Django, PostgreSQL, GNU, Flask) and eight child sitemaps they point to.

```
documents: 16
both say invalid: 1   both say valid: 15
we say invalid, oracle valid (extra): 0   we say valid, oracle invalid (missed): 0
verdict agreement: 100.00%   our precision vs oracle: 100.0%   recall vs oracle: 100.0%
```

The one file both call invalid is the PostgreSQL sitemap, whose entries do not follow the schema's child order (`loc`, `lastmod`, `changefreq`, `priority`).
Fifteen of sixteen being valid says little about recall, so sections 2 and 3 exist.

## 2. Mechanical mutations

The 16 real files were cut to their first 25 entries and then changed in 57 mechanical ways. Some of those are harmless changes (a valid `lastmod` form, a comment, CDATA) that act as controls. The schema labelled every result. `oracle` and `ours` are the numbers of mutated documents called invalid.

```
base documents: 16 (real sitemaps cut to their first 25 entries)
mutation                   n  oracle  ours  agree
loc-short                 16      16    16     16
loc-long                  16      16    16     16
loc-ok-long               16       0     0     16
loc-empty                 16      16    16     16
loc-drop                  16      16    16     16
changefreq-capital        16      16    16     16
changefreq-ok             16       7     7     16
changefreq-bad            16      16    16     16
changefreq-empty          16      16    16     16
priority-high             16      16    16     16
priority-negative         16      16    16     16
priority-word             16      16    16     16
priority-ok               16       3     3     16
priority-one              16       3     3     16
priority-exp              16      16    16     16
priority-spaced           16       3     3     16
priority-comma            16      16    16     16
priority-dot-leading      16       3     3     16
priority-plus             16       3     3     16
order-swap                 5       5     5      5
duplicate-loc             16      16    16     16
unknown-child             16      16    16     16
attribute-on-item         16      16    16     16
attribute-on-root         16      16    16     16
stray-text                16      16    16     16
empty-root                16      16    16     16
wrong-root                16      16    16     16
child-inside-loc          16      16    16     16
unknown-root-child        16      16    16     16
lastmod-month-13          16      16    16     16
lastmod-feb-30            16      16    16     16
lastmod-word              16      16    16     16
lastmod-no-seconds        16      16    16     16
lastmod-year-only         16      16    16     16
lastmod-year-month        16      16    16     16
lastmod-no-tz             16       0     0     16
lastmod-24h               16       0     0     16
lastmod-24h-1s            16      16    16     16
lastmod-tz-15             16      16    16     16
lastmod-tz-14             16       0     0     16
lastmod-fraction          16       0     0     16
lastmod-date-tz           16       0     0     16
lastmod-ok-date           16       0     0     16
lastmod-empty             16      16    16     16
lastmod-leap-day          16       0     0     16
lastmod-non-leap          16      16    16     16
lastmod-slash             16      16    16     16
no-namespace              16      16    16     16
wrong-namespace           16      16    16     16
truncated                 16      16    16     16
unclosed-tag              16      16    16     16
bare-ampersand            16      16    16     16
bom-prefix                16       0     0     16
leading-blank-line        16      16    16     16
comment-inside            16       0     0     16
cdata-loc                 16       0     0     16
whitespace-in-loc         16       0     0     16

documents: 901
both say invalid: 635   both say valid: 266
we say invalid, oracle valid (extra): 0   we say valid, oracle invalid (missed): 0
verdict agreement: 100.00%   our precision vs oracle: 100.0%   recall vs oracle: 100.0%
```

## 3. Random edits

1 to 3 random edits (replace a text value, rename a tag, delete, duplicate or move an element, add an attribute, change a namespace) of a real 25-entry sitemap, with text values drawn from a pool that includes edge cases for dates, priorities, URLs and whitespace.

| Batch | Documents | Disagreements | What it was for |
|---|---|---|---|
| seed 5 (before fixes) | 3,000 | 9 | found: the `loc-not-uri` check was missing; the oracle needed the extension step above |
| seed 5 (after the `loc-not-uri` fix) | 3,000 | 0 | |
| seeds 6, 7 (pool extended with URL edge cases) | 5,000 each | 56 and 43 | found: spaces, braces and pipes pass the schema's anyURI check; moved to `protocol` |
| seed 6, 7, 8 (after that fix) | 5,000 each | 0, 0, 0 | seed 8 was not used to find bugs |
| **seed 11, run once after the last change** | **10,000** | **0** | |

```
fuzzed documents: 10000 (1 to 3 random edits of a real sitemap cut to 25 entries, seed 11)
documents: 10000
both say invalid: 6388   both say valid: 3612
we say invalid, oracle valid (extra): 0   we say valid, oracle invalid (missed): 0
verdict agreement: 100.00%   our precision vs oracle: 100.0%   recall vs oracle: 100.0%
```

Seeds 5 to 7 were used to find bugs, so the zero disagreements on them show the fixes worked, not that the tool is right. Seeds 8 and 11 were run after the last change to the rules. The random edits come from our own generator, so they only reach the cases we thought to generate; agreement on them is not a claim about every sitemap.

## 4. Extensions: image, video and news (added 2026-11-30, version 0.2.0)

`eval/run_eval_extensions.py`. The oracle is **Google's published XML Schemas** for the extensions (`sitemap-image/1.1`, `sitemap-video/1.1`, `sitemap-news/0.9`, downloaded from google.com on 2026-11-30; SHA-256 `ad08899b...`, `1c9efc3a...`, `550ff18e...` for image, video, news), validated with libxml2 through `lxml` 6.2.0. Each extension element that is a direct child of `<url>` is validated on its own against the schema for its namespace, which is what the sitemaps.org schema's `processContents="strict"` asks for. Only `image-*`, `video-*` and `news-*` errors are compared (`image-too-many` is excluded because the 1,000-image limit is Google help text, not schema). The schemas and the real files are not in this repository.

### Real sitemaps

13 sitemap files from news, blog and shop sites were downloaded; 10 contain image, video or news elements (3 only declare the namespaces).

```
documents: 10
both say invalid: 2   both say valid: 8
we say invalid, oracle valid (extra): 0   we say valid, oracle invalid (missed): 0
verdict agreement: 100.00%   our precision vs oracle: 100.0%   recall vs oracle: 100.0%
```

The two invalid files: one news sitemap uses a `news:language` value with a region (`fa-af`), which the schema's pattern does not allow, and another puts `news:title` before `news:publication_date`. A large shop sitemap passes this comparison but gets `extension-order` errors: its `image:image` elements come before `<lastmod>`, which the sitemaps.org schema forbids (its `tUrl` sequence ends with the extension wildcard). That rule is not part of this measurement.

### Generated documents

One to three `<url>` entries, each with one or two image, video or news elements built valid and then given 0 to 3 random edits (new value from a pool of edge cases, delete, duplicate, move, add or remove attributes, unknown child, stray text, extra optional child).

| Batch | Documents | Disagreements | What it was for |
|---|---|---|---|
| seeds 21, 22 (development) | 3,000 each | 0, 0 | first runs; no rule changes were needed |
| **seed 31, run after the last change** | **10,000** | **0** | |

```
generated documents: 10000 (image, video and news elements with 0 to 3 random edits, seed 31)
documents: 10000
both say invalid: 7819   both say valid: 2181
we say invalid, oracle valid (extra): 0   we say valid, oracle invalid (missed): 0
verdict agreement: 100.00%   our precision vs oracle: 100.0%   recall vs oracle: 100.0%
```

The generator is ours, so it only reaches the cases we thought to generate, and most generated documents are invalid. hreflang (`xhtml:link`) has no schema, so its rules are covered by unit tests only.
