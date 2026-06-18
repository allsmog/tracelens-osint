from __future__ import annotations

import hashlib

import httpx

from tracelens.evidence import extract_page_evidence

_HTML = """
<!doctype html><html><head>
<title>  Alice  ·  GitHub </title>
<link rel="canonical" href="https://github.com/alice">
<meta property="og:title" content="Alice (alice)">
<meta name="og:description" content="Software &amp; chaos">
<meta property="og:image" content="https://img.test/a.png">
</head><body>hi</body></html>
"""


def _resp(url: str, **kw) -> httpx.Response:
    return httpx.Response(request=httpx.Request("GET", url), **kw)


def test_extract_basic_fields() -> None:
    resp = _resp(
        "https://github.com/alice",
        status_code=200,
        text=_HTML,
        headers={"content-type": "text/html", "server": "github.com"},
    )
    ev = extract_page_evidence(resp, elapsed_ms=42)
    assert ev.title == "Alice · GitHub"
    assert ev.canonical_url == "https://github.com/alice"
    assert ev.og_title == "Alice (alice)"
    assert ev.og_description == "Software & chaos"  # entity-decoded
    assert ev.og_image == "https://img.test/a.png"
    assert ev.http_status == 200
    assert ev.server == "github.com"
    assert ev.elapsed_ms == 42
    assert ev.content_sha256 == hashlib.sha256(_HTML.encode()).hexdigest()


def test_redirect_chain() -> None:
    history = [httpx.Response(301, request=httpx.Request("GET", "https://a.test/u"))]
    resp = httpx.Response(
        200,
        text="<title>ok</title>",
        request=httpx.Request("GET", "https://b.test/u"),
        history=history,
    )
    ev = extract_page_evidence(resp)
    assert ev.redirect_chain[0] == "https://a.test/u"
    assert ev.redirect_chain[-1] == "https://b.test/u"
    assert ev.final_url == "https://b.test/u"


def test_no_metadata_is_tolerated() -> None:
    resp = _resp("https://x.test/u", status_code=404, text="Not Found")
    ev = extract_page_evidence(resp)
    assert ev.title is None
    assert ev.canonical_url is None
    assert ev.content_sha256
