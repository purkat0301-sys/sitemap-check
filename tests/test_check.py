import datetime as dt
import gzip

import pytest

from conftest import NS, codes, url, urlset
from sitemap_check.check import check_bytes, valid_date, valid_datetime, valid_lastmod, valid_uri_reference


def test_minimal_valid():
    assert codes(urlset(url())) == set()


def test_all_children_valid():
    raw = urlset(url(lastmod="2026-01-02", changefreq="daily", priority="0.8"))
    assert codes(raw) == set()


@pytest.mark.parametrize("value", ["2026-01-02", "2026-01-02T10:00:00Z", "2026-01-02T10:00:00+08:00", "2026-01-02T10:00:00.123Z", "2024-02-29", "2026-01-02Z", "2026-01-02T24:00:00", "2026-01-02T10:00:00"])
def test_lastmod_valid(value):
    assert valid_lastmod(value)


@pytest.mark.parametrize("value", ["2026-13-01", "2026-02-30", "2025-02-29", "2026", "2026-01", "2026-01-02T10:00Z", "yesterday", "", "2026/01/02", "2026-01-02T24:00:01", "2026-01-02T10:00:00+15:00", "2026-1-2"])
def test_lastmod_invalid(value):
    assert not valid_lastmod(value)


def test_date_and_datetime_helpers():
    assert valid_date("2026-01-02") and not valid_date("2026-01-02T10:00:00Z")
    assert valid_datetime("2026-01-02T10:00:00Z") and not valid_datetime("2026-01-02")


def test_lastmod_error_reported():
    assert "lastmod-invalid" in codes(urlset(url(lastmod="2026-02-30")), "error")


@pytest.mark.parametrize("value", ["0", "1", "0.5", "1.0", ".5", "0.0", "+0.5", "1."])
def test_priority_valid(value):
    assert codes(urlset(url(priority=value))) == set()


@pytest.mark.parametrize("value", ["1.5", "-0.1", "high", "", "1e0", "0,5", "NaN"])
def test_priority_invalid(value):
    assert "priority-invalid" in codes(urlset(url(priority=value)), "error")


@pytest.mark.parametrize("value", ["always", "hourly", "daily", "weekly", "monthly", "yearly", "never"])
def test_changefreq_valid(value):
    assert codes(urlset(url(changefreq=value))) == set()


@pytest.mark.parametrize("value", ["Weekly", "sometimes", "", "week"])
def test_changefreq_invalid(value):
    assert "changefreq-invalid" in codes(urlset(url(changefreq=value)), "error")


def test_missing_loc():
    assert "loc-missing" in codes(urlset(url(loc=None, lastmod="2026-01-02")), "error")


def test_children_out_of_order():
    raw = urlset(f"<url><lastmod>2026-01-02</lastmod><loc>https://example.com/a</loc></url>")
    assert "element-order" in codes(raw, "error")


def test_duplicate_child():
    raw = urlset("<url><loc>https://example.com/a</loc><loc>https://example.com/b</loc></url>")
    assert "duplicate-element" in codes(raw, "error")


def test_unknown_child_and_attribute():
    assert "unexpected-element" in codes(urlset("<url><loc>https://example.com/a</loc><title>x</title></url>"), "error")
    assert "unexpected-attribute" in codes(urlset('<url id="1"><loc>https://example.com/a</loc></url>'), "error")


def test_stray_text():
    assert "unexpected-text" in codes(urlset("<url>oops<loc>https://example.com/a</loc></url>"), "error")


def test_extension_elements_are_allowed():
    raw = (
        f'<urlset xmlns="{NS}" xmlns:xhtml="http://www.w3.org/1999/xhtml">'
        '<url><loc>https://example.com/en</loc>'
        '<xhtml:link rel="alternate" hreflang="de" href="https://example.com/de"/></url></urlset>'
    ).encode()
    assert codes(raw, "error") == set()


@pytest.mark.parametrize(
    "loc,expected",
    [
        ("/relative/path/page", "loc-not-absolute"),
        ("ftp://example.com/file.xml", "loc-not-absolute"),
        ("https://", "loc-length"),
        ("https://example.com/a%zzb", "loc-not-uri"),
        ("2026-11-29T10:00:00Z", "loc-not-uri"),
    ],
)
def test_bad_locs(loc, expected):
    assert expected in codes(urlset(url(loc)), "error")


def test_loc_length_limits():
    ok = "https://example.com/" + "a" * (2048 - len("https://example.com/"))
    assert "loc-length" not in codes(urlset(url(ok)))
    assert "loc-length" in codes(urlset(url(ok + "a")))
    assert "loc-length" in codes(urlset(url("http://a.io")))  # 11 characters


def test_loc_spaces_and_unsafe_characters_are_protocol_findings():
    assert "loc-invalid-url" in codes(urlset(url("https://example.com/a b/c")), "error", "protocol")
    assert "loc-unescaped-char" in codes(urlset(url("https://example.com/{id}")), "warning", "protocol")
    assert "loc-unescaped-char" not in codes(urlset(url("https://example.com/%7Bid%7D")))


def test_loc_whitespace_around_is_a_warning():
    assert "loc-whitespace" in codes(urlset("<url><loc>\n  https://example.com/a\n</loc></url>"), "warning")


def test_fragment_and_double_escape_warn():
    assert "loc-fragment" in codes(urlset(url("https://example.com/a#top")), "warning")
    assert "loc-double-escaped" in codes(urlset(url("https://example.com/a?x=1&amp;amp;y=2")), "warning")


def test_valid_uri_reference():
    assert valid_uri_reference("https://example.com/a?b=c#d")
    assert valid_uri_reference("/relative")
    assert valid_uri_reference("a/b:c")
    assert not valid_uri_reference("%zz")
    assert not valid_uri_reference("1http://x")


def test_duplicate_loc():
    assert "duplicate-loc" in codes(urlset(url(), url()), "warning")


def test_other_host_with_and_without_site_url():
    raw = urlset(url("https://example.com/a"), url("https://other.example.org/b"))
    assert "loc-other-host" in codes(raw, "error", site_url="https://example.com")
    assert codes(raw, "warning") >= {"loc-other-host"}  # no site url: the odd one out is a warning
    assert "loc-other-host" not in codes(urlset(url("https://example.com/a")), site_url="https://example.com")


def test_mixed_schemes():
    assert "mixed-schemes" in codes(urlset(url("https://example.com/a"), url("http://example.com/b")), "warning")


def test_lastmod_in_future_only_with_today():
    raw = urlset(url(lastmod="2030-01-01"))
    assert "lastmod-future" not in codes(raw)
    assert "lastmod-future" in codes(raw, today=dt.date(2026, 11, 29))


def test_url_limit():
    entries = "".join(url(f"https://example.com/{i}") for i in range(50_001))
    assert "too-many-urls" in codes(urlset(entries), "error")
    assert "too-many-urls" not in codes(urlset(entries[: entries.rfind("<url>")]))


def test_size_limit():
    pad = b" " * (50 * 1024 * 1024)
    assert "file-too-large" in codes(urlset(url()) + pad, "error")


def test_index_valid_and_entries():
    raw = urlset("<sitemap><loc>https://example.com/s1.xml</loc><lastmod>2026-01-02</lastmod></sitemap>", root="sitemapindex")
    issues, sm = check_bytes(raw)
    assert issues == [] and sm.kind == "index" and sm.urls[0]["loc"] == "https://example.com/s1.xml"


def test_index_rejects_url_children():
    raw = urlset("<sitemap><loc>https://example.com/s1.xml</loc><priority>0.5</priority></sitemap>", root="sitemapindex")
    assert "unexpected-element" in codes(raw, "error")


def test_index_entry_that_is_not_a_sitemap_is_info():
    raw = urlset("<sitemap><loc>https://example.com/page.html</loc></sitemap>", root="sitemapindex")
    assert "index-entry-not-sitemap" in codes(raw)


def test_item_in_wrong_container():
    assert "unexpected-element" in codes(urlset("<sitemap><loc>https://example.com/s.xml</loc></sitemap>"), "error")


@pytest.mark.parametrize(
    "raw,expected",
    [
        (b"", "xml-not-wellformed"),
        (b"<urlset", "xml-not-wellformed"),
        (b'<urlset xmlns="' + NS.encode() + b'"><url></urlset>', "xml-not-wellformed"),
        (b'<urlset xmlns="' + NS.encode() + b'"><url><loc>https://a.example/?a=1&b=2</loc></url></urlset>', "xml-not-wellformed"),
        (b'<urlset xmlns="http://example.com/other"></urlset>', "wrong-namespace"),
        (b"<urlset></urlset>", "wrong-namespace"),
        (b'<feed xmlns="' + NS.encode() + b'"></feed>', "wrong-root"),
        (b'<urlset xmlns="' + NS.encode() + b'"></urlset>', "empty"),
    ],
)
def test_document_level_errors(raw, expected):
    assert expected in codes(raw, "error")


def test_doctype_and_entities_are_refused():
    bomb = b'<?xml version="1.0"?><!DOCTYPE urlset [<!ENTITY a "aaaa">]><urlset xmlns="' + NS.encode() + b'"><url><loc>&a;</loc></url></urlset>'
    assert "xml-not-wellformed" in codes(bomb, "error")


def test_gzip_input():
    raw = gzip.compress(urlset(url()))
    assert codes(raw) == set()
    assert "not-readable" in codes(b"\x1f\x8b not really gzip", "error")


def test_utf8_bom_and_comments_are_fine():
    raw = b"\xef\xbb\xbf" + urlset("<!-- a comment -->" + url())
    assert codes(raw, "error") == set()


def test_cdata_loc():
    assert codes(urlset("<url><loc><![CDATA[https://example.com/a?x=1&y=2]]></loc></url>"), "error") == set()


def test_line_numbers_point_at_the_entry():
    raw = b'<urlset xmlns="' + NS.encode() + b'">\n<url><loc>https://example.com/a</loc></url>\n<url><loc>/bad/relative/path</loc></url>\n</urlset>'
    issues, _ = check_bytes(raw)
    bad = [i for i in issues if i.code == "loc-not-absolute"][0]
    assert bad.line == 3 and bad.where == "url[2].loc"
