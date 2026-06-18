"""Evidence capture.

Turns an :class:`httpx.Response` into a :class:`PageEvidence` record: the
metadata that makes a result reproducible and defensible later — page title,
canonical URL, Open Graph tags, a content hash, the redirect chain, timing, and
the serving host. Parsing is regex-based to avoid a heavyweight HTML dependency
in the core install; it is tolerant of malformed markup and never raises.
"""

from __future__ import annotations

import hashlib
import html
import re

import httpx

from tracelens.models import PageEvidence

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_CANONICAL_RE = re.compile(
    r"""<link\b[^>]*\brel\s*=\s*["']?canonical["']?[^>]*>""", re.IGNORECASE
)
_HREF_RE = re.compile(r"""\bhref\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_META_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(r"""\b([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")
_WHITESPACE_RE = re.compile(r"\s+")

# Parse at most this many characters of the body for metadata extraction; the
# head of the document is where all the tags we care about live.
_PARSE_LIMIT = 200_000


def _clean(text: str | None) -> str | None:
    if text is None:
        return None
    collapsed = _WHITESPACE_RE.sub(" ", html.unescape(text)).strip()
    return collapsed or None


def _parse_meta_tags(head: str) -> dict[str, str]:
    """Return a mapping of og:* / name=* meta keys to their content values."""
    result: dict[str, str] = {}
    for tag in _META_RE.findall(head):
        attrs: dict[str, str] = {}
        for match in _ATTR_RE.finditer(tag):
            key = match.group(1).lower()
            value = match.group(2) or match.group(3) or match.group(4) or ""
            attrs[key] = value
        key = attrs.get("property") or attrs.get("name")
        content = attrs.get("content")
        if key and content is not None:
            result.setdefault(key.lower(), content)
    return result


def extract_page_evidence(
    response: httpx.Response,
    *,
    elapsed_ms: int | None = None,
    body: bytes | str | None = None,
) -> PageEvidence:
    """Build a :class:`PageEvidence` from a response.

    ``body`` may be supplied when the caller already has the (possibly
    size-capped) content, avoiding a second decode; otherwise ``response.text``
    is used.
    """
    if isinstance(body, bytes):
        raw = body
        text = body.decode(response.encoding or "utf-8", errors="replace")
    elif isinstance(body, str):
        text = body
        raw = body.encode("utf-8", errors="replace")
    else:
        raw = response.content
        text = response.text

    head = text[:_PARSE_LIMIT]

    title_match = _TITLE_RE.search(head)
    title = _clean(title_match.group(1)) if title_match else None

    canonical_url = None
    canon_match = _CANONICAL_RE.search(head)
    if canon_match:
        href = _HREF_RE.search(canon_match.group(0))
        if href:
            canonical_url = _clean(href.group(1))

    meta = _parse_meta_tags(head)

    redirect_chain = [str(r.url) for r in response.history]
    if str(response.url) not in redirect_chain:
        redirect_chain.append(str(response.url))

    content_length = response.headers.get("content-length")
    parsed_length = int(content_length) if content_length and content_length.isdigit() else len(raw)

    return PageEvidence(
        requested_url=str(response.request.url) if response.request else str(response.url),
        final_url=str(response.url),
        http_status=response.status_code,
        title=title,
        canonical_url=canonical_url,
        og_title=_clean(meta.get("og:title")),
        og_description=_clean(meta.get("og:description")),
        og_image=_clean(meta.get("og:image")),
        content_type=response.headers.get("content-type"),
        content_length=parsed_length,
        # No body (e.g. a HEAD request) => no content hash, rather than the
        # misleading hash of an empty byte string.
        content_sha256=hashlib.sha256(raw).hexdigest() if raw else None,
        redirect_chain=redirect_chain,
        elapsed_ms=elapsed_ms,
        server=response.headers.get("server"),
    )
