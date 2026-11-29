import gzip
import json
from pathlib import Path

import pytest

from conftest import url, urlset
from sitemap_check.cli import main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def run(capsys, *args):
    code = main([str(a) for a in args])
    return code, capsys.readouterr().out


def test_good_example(capsys):
    code, out = run(capsys, EXAMPLES / "good.xml")
    assert code == 0 and "ok" in out and "0 error(s)" in out


def test_broken_example(capsys):
    code, out = run(capsys, EXAMPLES / "broken.xml", "--site-url", "https://shop.example.test")
    assert code == 1
    for c in ("lastmod-invalid", "priority-invalid", "changefreq-invalid", "element-order", "loc-not-absolute", "loc-other-host", "duplicate-loc"):
        assert c in out
    assert "6 error(s), 1 warning(s)" in out


def test_site_example(capsys):
    code, out = run(capsys, EXAMPLES / "site.xml", "--site-url", "https://shop.example.test", "--root", EXAMPLES / "site", "--robots", EXAMPLES / "robots.txt")
    assert code == 1
    for c in ("blocked-by-robots", "loc-noindex", "loc-canonical-differs", "loc-no-file", "file-not-in-sitemap"):
        assert c in out


def test_strict_turns_warnings_into_failures(tmp_path, capsys):
    f = tmp_path / "s.xml"
    f.write_bytes(urlset(url(), url()))
    assert run(capsys, f)[0] == 0
    assert run(capsys, f, "--strict")[0] == 1


def test_ignore_and_groups(tmp_path, capsys):
    f = tmp_path / "s.xml"
    f.write_bytes(urlset(url("/relative/page")))
    assert run(capsys, f)[0] == 1
    assert run(capsys, f, "--ignore", "loc-not-absolute")[0] == 0
    assert run(capsys, f, "--groups", "schema")[0] == 0


def test_unknown_group_and_missing_file(tmp_path, capsys):
    f = tmp_path / "s.xml"
    f.write_bytes(urlset(url()))
    assert main([str(f), "--groups", "nope"]) == 2
    assert main([str(tmp_path / "missing.xml")]) == 2
    assert main([str(f), "--robots", str(tmp_path / "missing.txt")]) == 2


def test_json_output(tmp_path, capsys):
    f = tmp_path / "s.xml"
    f.write_bytes(urlset(url(priority="9")))
    code, out = run(capsys, f, "--format", "json")
    data = json.loads(out)
    assert code == 1 and data[0]["file"] == str(f) and data[0]["issues"][0]["code"] == "priority-invalid"


def test_github_format(tmp_path, capsys):
    f = tmp_path / "s.xml"
    f.write_bytes(urlset(url(priority="9")))
    _, out = run(capsys, f, "--format", "github")
    assert out.startswith("::error file=") and "title=priority-invalid" in out


def test_gzip_file(tmp_path, capsys):
    f = tmp_path / "s.xml.gz"
    f.write_bytes(gzip.compress(urlset(url())))
    assert run(capsys, f)[0] == 0


def test_index_is_followed_with_root(tmp_path, capsys):
    (tmp_path / "index.html").write_text("<html><head></head></html>")
    (tmp_path / "s1.xml").write_bytes(urlset(url("https://e.com/"), url("https://e.com/")))
    idx = tmp_path / "sitemap.xml"
    idx.write_bytes(urlset("<sitemap><loc>https://e.com/s1.xml</loc></sitemap><sitemap><loc>https://e.com/s2.xml</loc></sitemap>", root="sitemapindex"))
    code, out = run(capsys, idx, "--root", tmp_path, "--site-url", "https://e.com")
    assert "s1.xml" in out and "duplicate-loc" in out  # the child was read
    assert "loc-no-file" in out  # s2.xml does not exist
    assert code == 1


def test_info_hidden_by_default_and_shown_with_level(tmp_path, capsys):
    f = tmp_path / "s.xml"
    f.write_bytes(urlset(url("https://e.com/")))
    r = tmp_path / "robots.txt"
    r.write_text("User-agent: *\nDisallow:\n")
    _, out = run(capsys, f, "--robots", r)
    assert "robots-no-sitemap-line" not in out
    _, out = run(capsys, f, "--robots", r, "--level", "info")
    assert "robots-no-sitemap-line" in out
