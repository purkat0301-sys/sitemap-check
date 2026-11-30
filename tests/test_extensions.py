import pytest
from conftest import NS

from sitemap_check.check import check_bytes
from sitemap_check.extensions import t_stock_tickers

IMG = "http://www.google.com/schemas/sitemap-image/1.1"
VID = "http://www.google.com/schemas/sitemap-video/1.1"
NEWS = "http://www.google.com/schemas/sitemap-news/0.9"
XHTML = "http://www.w3.org/1999/xhtml"


def doc(*urls: str) -> bytes:
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="{NS}" xmlns:image="{IMG}" xmlns:video="{VID}" '
            f'xmlns:news="{NEWS}" xmlns:xhtml="{XHTML}">{"".join(urls)}</urlset>').encode()


def entry(ext: str, loc="https://example.com/page", std="") -> str:
    return f"<url><loc>{loc}</loc>{std}{ext}</url>"


def ext_codes(raw: bytes, level=None) -> set[str]:
    issues, _ = check_bytes(raw)
    assert all(i.group == "extensions" for i in issues if i.code.split("-")[0] in ("image", "video", "news", "hreflang", "extension"))
    return {i.code for i in issues if i.group == "extensions" and (level is None or i.level == level)}


GOOD_VIDEO = ("<video:video><video:thumbnail_loc>https://example.com/t.jpg</video:thumbnail_loc>"
              "<video:title>Grilling steaks</video:title><video:description>How to</video:description>"
              "<video:content_loc>https://example.com/v.mp4</video:content_loc>{extra}</video:video>")
GOOD_NEWS = ("<news:news><news:publication><news:name>The Example Times</news:name><news:language>en</news:language>"
             "</news:publication>{mid}<news:publication_date>2026-11-29</news:publication_date>"
             "<news:title>Company A, B in merger talks</news:title>{end}</news:news>")


def video(extra=""):
    return GOOD_VIDEO.format(extra=extra)


def news(mid="", end=""):
    return GOOD_NEWS.format(mid=mid, end=end)


# ---- image
def test_good_image_sitemap_has_no_issues():
    img = ("<image:image><image:loc>https://example.com/a.jpg</image:loc><image:caption>A</image:caption>"
           "<image:title>T</image:title><image:license>https://example.com/l</image:license></image:image>")
    assert ext_codes(doc(entry(img + img))) == set()


@pytest.mark.parametrize("img, code", [
    ("<image:image><image:caption>A</image:caption></image:image>", "image-missing"),
    ("<image:image><image:title>T</image:title><image:loc>https://example.com/a.jpg</image:loc></image:image>", "image-order"),
    ("<image:image><image:loc>https://example.com/a.jpg</image:loc><image:width>5</image:width></image:image>", "image-structure"),
    ("<image:image><image:loc>https://example.com/a.jpg</image:loc><image:loc>https://example.com/b.jpg</image:loc></image:image>", "image-structure"),
    ("<image:image><image:loc>http://exa mple.com/%zz</image:loc></image:image>", "image-value"),
    ('<image:image size="1"><image:loc>https://example.com/a.jpg</image:loc></image:image>', "image-attribute"),
    ("<image:image>text<image:loc>https://example.com/a.jpg</image:loc></image:image>", "image-structure"),
    ("<image:picture/>", "image-structure"),
])
def test_image_errors(img, code):
    assert code in ext_codes(doc(entry(img)), "error")


def test_image_limit_is_google_not_schema():
    img = "<image:image><image:loc>https://example.com/a.jpg</image:loc></image:image>"
    assert ext_codes(doc(entry(img * 1000))) == set()
    issues, _ = check_bytes(doc(entry(img * 1001)))
    assert [i.code for i in issues] == ["image-too-many"] and "not in the schema" in issues[0].message


# ---- video
def test_good_video_with_optional_parts():
    extra = ('<video:player_loc allow_embed="Yes">https://example.com/p</video:player_loc><video:duration>600</video:duration>'
             "<video:expiration_date>2027-01-01T00:00:00+08:00</video:expiration_date><video:rating>4.2</video:rating>"
             "<video:view_count>12</video:view_count><video:tag>a</video:tag><video:tag>b</video:tag>"
             "<video:family_friendly>no</video:family_friendly>"
             '<video:restriction relationship="allow">KZ CN</video:restriction>'
             '<video:price currency="EUR" type="rent">1.99</video:price>'
             "<video:tvshow><video:show_title>S</video:show_title><video:video_type>clip</video:video_type>"
             "<video:season_number>1</video:season_number></video:tvshow>"
             '<video:platform relationship="deny">tv</video:platform><video:live>NO</video:live>'
             '<video:id type="url">https://example.com/id</video:id>')
    assert ext_codes(doc(entry(video(extra)))) == set()


@pytest.mark.parametrize("extra, code", [
    ("<video:duration>28801</video:duration>", "video-value"),
    ("<video:duration>1.5</video:duration>", "video-value"),
    ("<video:rating>5.1</video:rating>", "video-value"),
    ("<video:family_friendly>true</video:family_friendly>", "video-value"),
    ("<video:family_friendly> yes</video:family_friendly>", "video-value"),
    ("<video:restriction>KZ</video:restriction>", "video-attribute"),
    ('<video:restriction relationship="allow">kz</video:restriction>', "video-value"),
    ('<video:price currency="eur">1</video:price>', "video-attribute"),
    ('<video:platform relationship="allow">desktop</video:platform>', "video-value"),
    ("<video:tvshow><video:show_title>S</video:show_title></video:tvshow>", "video-missing"),
    ("<video:tvshow><video:show_title>S</video:show_title><video:video_type>clip</video:video_type>"
     "<video:season_number>0</video:season_number></video:tvshow>", "video-value"),
    ("<video:publication_date>2026-11-29T10:00Z</video:publication_date>", "video-value"),
    ("<video:id>x</video:id>", "video-attribute"),
    ("<video:tag>x</video:tag>" * 33, "video-structure"),
    ("<video:live>yes</video:live><video:duration>5</video:duration>", "video-order"),
])
def test_video_errors(extra, code):
    assert code in ext_codes(doc(entry(video(extra))), "error")


def test_video_title_length_and_required():
    long_title = GOOD_VIDEO.replace("Grilling steaks", "x" * 101).format(extra="")
    assert "video-value" in ext_codes(doc(entry(long_title)))
    no_thumb = video().replace("<video:thumbnail_loc>https://example.com/t.jpg</video:thumbnail_loc>", "")
    assert "video-missing" in ext_codes(doc(entry(no_thumb)))


# ---- news
def test_good_news():
    assert ext_codes(doc(entry(news("<news:access>Subscription</news:access><news:genres>Blog, OpEd</news:genres>",
                                     "<news:keywords>a, b</news:keywords><news:stock_tickers>NASDAQ:A, NYSE:B</news:stock_tickers>")))) == set()


@pytest.mark.parametrize("mid, end, code", [
    ("<news:access>Free</news:access>", "", "news-value"),
    ("<news:genres>blog</news:genres>", "", "news-value"),
    ("", "<news:stock_tickers>A:1, B:2, C:3, D:4, E:5, F:6</news:stock_tickers>", "news-value"),
    ("", "<news:stock_tickers>NASDAQ_X:A</news:stock_tickers>", "news-value"),
    ("", "<news:keywords>a</news:keywords><news:keywords>b</news:keywords>", "news-structure"),
])
def test_news_errors(mid, end, code):
    assert code in ext_codes(doc(entry(news(mid, end))), "error")


def test_news_language_and_missing_parts():
    assert "news-value" in ext_codes(doc(entry(news().replace(">en<", ">EN<"))))
    assert ext_codes(doc(entry(news().replace(">en<", ">zh-cn<")))) == set()
    no_date = news().replace("<news:publication_date>2026-11-29</news:publication_date>", "")
    assert "news-missing" in ext_codes(doc(entry(no_date)))


def test_stock_tickers_use_xsd_word_characters():
    assert t_stock_tickers("") is None and t_stock_tickers("TSE:7203") is None
    assert t_stock_tickers("A:B,C:D") is None and t_stock_tickers("A:B,  C:D") is None
    assert t_stock_tickers("A:B; C:D") and t_stock_tickers("AB") and t_stock_tickers("A_B:C")


# ---- position of extension elements
def test_extension_before_standard_child_is_an_error():
    img = "<image:image><image:loc>https://example.com/a.jpg</image:loc></image:image>"
    raw = doc(f"<url><loc>https://example.com/</loc>{img}<lastmod>2026-11-29</lastmod><priority>0.5</priority></url>")
    issues, _ = check_bytes(raw)
    assert [i.code for i in issues if i.group == "extensions"] == ["extension-order"]


# ---- hreflang
def alt(lang, href, rel="alternate"):
    return f'<xhtml:link rel="{rel}" hreflang="{lang}" href="{href}"/>'


EN, DE = "https://example.com/en", "https://example.com/de"


def test_reciprocal_hreflang_set_is_clean():
    links = alt("en", EN) + alt("de", DE) + alt("x-default", EN)
    assert ext_codes(doc(entry(links, EN), entry(links, DE))) == set()


def test_hreflang_problems():
    assert "hreflang-code" in ext_codes(doc(entry(alt("en_US", EN) + alt("de", DE), EN)))
    assert "hreflang-code" in ext_codes(doc(entry(alt("english", EN), EN)))
    assert "hreflang-rel" in ext_codes(doc(entry(alt("de", DE, rel="canonical") + alt("en", EN), EN)))
    assert "hreflang-href" in ext_codes(doc(entry(alt("de", "/de") + alt("en", EN), EN)))
    assert "hreflang-missing" in ext_codes(doc(entry('<xhtml:link rel="alternate" href="https://example.com/de"/>', EN)))
    assert "hreflang-duplicate" in ext_codes(doc(entry(alt("de", DE) + alt("de", EN + "/x") + alt("en", EN), EN)))
    assert ext_codes(doc(entry(alt("zh-Hant-TW", DE) + alt("es-419", EN), EN))) == set()


def test_hreflang_self_and_reciprocal_warnings():
    assert ext_codes(doc(entry(alt("de", DE), EN)), "warning") == {"hreflang-no-self"}
    one_way = doc(entry(alt("en", EN) + alt("de", DE), EN), entry(alt("de", DE), DE))
    assert "hreflang-not-reciprocal" in ext_codes(one_way, "warning")


def test_groups_flag_filters_extensions(tmp_path, capsys):
    from sitemap_check.cli import main
    f = tmp_path / "s.xml"
    f.write_bytes(doc(entry("<image:image><image:caption>A</image:caption></image:image>")))
    assert main([str(f)]) == 1
    assert "image-missing" in capsys.readouterr().out
    assert main([str(f), "--groups", "schema,protocol,site"]) == 0
