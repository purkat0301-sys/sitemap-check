import pytest

from sitemap_check.robots import parse


def allowed(text, path, agent="*"):
    return parse(text).allowed(path, agent)[0]


def test_empty_allows_everything():
    assert allowed("", "/anything")


def test_disallow_prefix():
    assert not allowed("User-agent: *\nDisallow: /private/", "/private/x")
    assert allowed("User-agent: *\nDisallow: /private/", "/public/x")


def test_empty_disallow_allows_all():
    assert allowed("User-agent: *\nDisallow:", "/x")


def test_longest_match_wins_and_allow_wins_ties():
    text = "User-agent: *\nDisallow: /a/\nAllow: /a/b/"
    assert allowed(text, "/a/b/c") and not allowed(text, "/a/c")
    assert allowed("User-agent: *\nDisallow: /a\nAllow: /a", "/a")


def test_wildcards_and_end_anchor():
    text = "User-agent: *\nDisallow: /*.pdf$\nDisallow: /tmp*/x"
    assert not allowed(text, "/files/a.pdf")
    assert allowed(text, "/files/a.pdf?x=1")
    assert not allowed(text, "/tmp123/x")


def test_specific_group_replaces_star_group():
    text = "User-agent: *\nDisallow: /\n\nUser-agent: examplebot\nDisallow: /nope"
    assert allowed(text, "/page", "ExampleBot")
    assert not allowed(text, "/nope", "examplebot/2.1")
    assert not allowed(text, "/page", "otherbot")


def test_groups_with_several_agents_and_comments():
    text = "User-agent: a\nUser-agent: b  # both\nDisallow: /x # comment\n"
    assert not allowed(text, "/x", "a") and not allowed(text, "/x", "b") and allowed(text, "/x", "c")


def test_sitemap_lines_collected():
    r = parse("Sitemap: https://example.com/s.xml\nUser-agent: *\nDisallow:\nsitemap: https://example.com/t.xml")
    assert r.sitemaps == ["https://example.com/s.xml", "https://example.com/t.xml"]


def test_case_of_directive_names_and_crlf():
    assert not allowed("USER-AGENT: *\r\nDISALLOW: /x\r\n", "/x")


def test_percent_encoding_is_normalised():
    assert not allowed("User-agent: *\nDisallow: /a%7Eb", "/a~b")


@pytest.mark.parametrize("path", ["/x?y=1", "/x"])
def test_query_is_part_of_the_target(path):
    assert not allowed("User-agent: *\nDisallow: /x", path)
