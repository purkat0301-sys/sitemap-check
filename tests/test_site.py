from pathlib import Path

from sitemap_check.robots import parse
from sitemap_check.site import check_robots, check_root, page_info, resolve, url_path


def recs(*locs):
    return [{"loc": loc, "where": f"url[{i + 1}]", "line": i + 1} for i, loc in enumerate(locs)]


def test_url_path_strips_base_path():
    assert url_path("https://e.com/docs/a/b", "/docs") == "/a/b"
    assert url_path("https://e.com/docs", "/docs") == "/"
    assert url_path("https://e.com/docsx/a", "/docs") == "/docsx/a"
    assert url_path("https://e.com", "") == "/"
    assert url_path("https://e.com/a%20b", "") == "/a b"


def make_site(tmp_path: Path):
    (tmp_path / "about").mkdir()
    (tmp_path / "about" / "index.html").write_text("<html><head><title>a</title></head></html>")
    (tmp_path / "post.html").write_text("<html><head><link rel='canonical' href='https://e.com/post'></head></html>")
    (tmp_path / "index.html").write_text("<html><head></head></html>")
    return tmp_path


def test_resolve_like_a_static_host(tmp_path):
    root = make_site(tmp_path)
    assert resolve(root, "/") == root / "index.html"
    assert resolve(root, "/about/") == root / "about" / "index.html"
    assert resolve(root, "/about") == root / "about" / "index.html"
    assert resolve(root, "/post") == root / "post.html"
    assert resolve(root, "/missing") is None


def test_resolve_never_leaves_the_root(tmp_path):
    root = make_site(tmp_path / "site") if (tmp_path / "site").mkdir() is None else None
    (tmp_path / "secret.html").write_text("x")
    assert resolve(root, "/../secret.html") is None
    assert resolve(root, "/../secret") is None


def test_page_info_noindex_and_canonical(tmp_path):
    f = tmp_path / "p.html"
    f.write_text('<html><head><meta name="ROBOTS" content="NoIndex, follow"><link rel="canonical" href="https://e.com/x"></head><body><meta name="robots" content="noindex"></body></html>')
    assert page_info(f) == (True, "https://e.com/x")
    g = tmp_path / "q.html"
    g.write_text("<html><head></head><body><meta name='robots' content='noindex'></body></html>")
    assert page_info(g) == (False, None)  # a meta tag in the body does not count


def test_check_root_findings(tmp_path):
    root = make_site(tmp_path)
    (root / "gone.html").write_text("<html><head><meta name='robots' content='noindex'></head></html>")
    (root / "extra.html").write_text("<html><head></head></html>")
    (root / "404.html").write_text("<html></html>")
    issues = check_root(recs("https://e.com/", "https://e.com/about/", "https://e.com/post", "https://e.com/gone", "https://e.com/nope"), root, "", "e.com")
    got = {(i.code, i.where) for i in issues}
    assert ("loc-noindex", "url[4]") in got
    assert ("loc-no-file", "url[5]") in got
    assert any(i.code == "file-not-in-sitemap" and i.where == "extra.html" for i in issues)
    assert not any(i.where == "404.html" for i in issues)
    assert not any(i.code == "loc-canonical-differs" for i in issues)


def test_canonical_differs(tmp_path):
    root = make_site(tmp_path)
    issues = check_root(recs("https://e.com/", "https://e.com/about/", "https://e.com/post"), root, "", "e.com")
    assert not any(i.code == "loc-canonical-differs" for i in issues)
    (root / "post.html").write_text("<html><head><link rel='canonical' href='https://e.com/other'></head></html>")
    issues = check_root(recs("https://e.com/", "https://e.com/about/", "https://e.com/post"), root, "", "e.com")
    assert any(i.code == "loc-canonical-differs" for i in issues)


def test_check_robots():
    r = parse("User-agent: *\nDisallow: /private\nSitemap: https://e.com/other.xml")
    issues = check_robots(recs("https://e.com/ok", "https://e.com/private/x", "https://e.com/p?private=1"), r, "*", "https://e.com/sitemap.xml")
    assert [i.where for i in issues if i.code == "blocked-by-robots"] == ["url[2]"]
    assert any(i.code == "robots-missing-sitemap" for i in issues)


def test_robots_without_sitemap_line_is_info():
    issues = check_robots(recs("https://e.com/ok"), parse(""), "*", None)
    assert [(i.code, i.level) for i in issues] == [("robots-no-sitemap-line", "info")]
