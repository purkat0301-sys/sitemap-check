import pytest

from sitemap_check.check import check_bytes

NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def urlset(*entries: str, ns: str = NS, root: str = "urlset") -> bytes:
    body = "".join(entries)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<{root} xmlns="{ns}">{body}</{root}>'.encode()


def url(loc="https://example.com/page", **kids) -> str:
    inner = f"<loc>{loc}</loc>" if loc is not None else ""
    inner += "".join(f"<{k}>{v}</{k}>" for k, v in kids.items())
    return f"<url>{inner}</url>"


def codes(raw: bytes, level=None, group=None, **kw) -> set[str]:
    issues, _ = check_bytes(raw, **kw)
    return {i.code for i in issues if (level is None or i.level == level) and (group is None or i.group == group)}


@pytest.fixture
def make():
    return urlset
