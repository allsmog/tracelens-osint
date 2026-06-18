from __future__ import annotations

import json

import httpx
import respx

from tracelens.catalog import Catalog, SourceSpec
from tracelens.models import MatchStatus, PageEvidence, SourceResult, UsernameScan
from tracelens.report import scan_to_csv, write_csv_report
from tracelens.sources import SourceAdapter, interpolate


async def _check(spec: SourceSpec, username: str):
    adapter = SourceAdapter(spec)
    async with httpx.AsyncClient(follow_redirects=True) as client:
        return await adapter.check(client, username, capture_evidence=True)


# --- request methods -----------------------------------------------------


@respx.mock
async def test_head_request_status_code() -> None:
    spec = SourceSpec(
        id="s", name="S", url_template="https://s.test/{username}", request_method="HEAD"
    )
    route = respx.head("https://s.test/u").mock(return_value=httpx.Response(200))
    result = await _check(spec, "u")
    assert route.called
    # HEAD can't inspect the body, so a 200 is "possible", not a confirmed "found".
    assert result.status == MatchStatus.possible
    assert any(s.name == "head_status_only" for s in result.signals)


@respx.mock
async def test_head_request_404_still_rejects() -> None:
    spec = SourceSpec(
        id="s", name="S", url_template="https://s.test/{username}", request_method="HEAD"
    )
    respx.head("https://s.test/u").mock(return_value=httpx.Response(404))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.rejected  # absence is still confident


@respx.mock
async def test_post_request_with_payload() -> None:
    spec = SourceSpec(
        id="api",
        name="API",
        url_template="https://api.test/lookup",
        request_method="POST",
        request_payload={"handle": "{username}"},
        detection="message",
        present_markers=['"exists": true'],
    )
    route = respx.post("https://api.test/lookup").mock(
        return_value=httpx.Response(200, text='{"exists": true}')
    )
    result = await _check(spec, "alice")
    assert result.status == MatchStatus.found
    sent = json.loads(route.calls.last.request.content)
    assert sent == {"handle": "alice"}  # payload interpolated


@respx.mock
async def test_per_source_headers_sent() -> None:
    spec = SourceSpec(
        id="s",
        name="S",
        url_template="https://s.test/{username}",
        headers={"X-Custom": "tracelens"},
    )
    route = respx.get("https://s.test/u").mock(return_value=httpx.Response(200, text="ok"))
    await _check(spec, "u")
    assert route.calls.last.request.headers["X-Custom"] == "tracelens"


def test_interpolate_helper() -> None:
    assert interpolate("user={username}", "bob") == "user=bob"
    assert interpolate({"a": ["{username}", 1]}, "bob") == {"a": ["bob", 1]}
    assert interpolate(None, "bob") is None


def test_head_with_message_detection_is_rejected() -> None:
    import pytest

    # HEAD returns no body, so 'message' detection would match everyone -> forbidden.
    with pytest.raises(ValueError):
        SourceSpec(
            id="bad",
            name="Bad",
            url_template="https://b/{username}",
            request_method="HEAD",
            detection="message",
            absent_markers=["nope"],
        )


def test_head_with_status_code_is_allowed() -> None:
    spec = SourceSpec(
        id="ok",
        name="OK",
        url_template="https://o/{username}",
        request_method="HEAD",
        detection="status_code",
    )
    assert spec.request_method == "HEAD"


# --- nsfw filtering -------------------------------------------------------


def _nsfw_catalog() -> Catalog:
    return Catalog(
        sources=[
            SourceSpec(id="safe", name="Safe", url_template="https://safe/{username}"),
            SourceSpec(id="adult", name="Adult", url_template="https://x/{username}", nsfw=True),
        ]
    )


def test_nsfw_excluded_by_default() -> None:
    cat = _nsfw_catalog()
    assert {s.id for s in cat.select()} == {"safe"}


def test_nsfw_included_when_requested() -> None:
    cat = _nsfw_catalog()
    assert {s.id for s in cat.select(include_nsfw=True)} == {"safe", "adult"}


def test_nsfw_returned_when_explicitly_named() -> None:
    cat = _nsfw_catalog()
    assert {s.id for s in cat.select(ids=["adult"])} == {"adult"}


# --- csv export -----------------------------------------------------------


def _scan() -> UsernameScan:
    return UsernameScan(
        username="alice",
        results=[
            SourceResult(
                source_id="github",
                source_name="GitHub",
                category="development",
                profile_url="https://github.com/alice",
                status=MatchStatus.found,
                confidence=0.85,
                http_status=200,
                evidence=PageEvidence(
                    requested_url="https://github.com/alice",
                    final_url="https://github.com/alice",
                    title="alice",
                    content_sha256="deadbeef",
                ),
            ),
            SourceResult(
                source_id="x",
                source_name="X",
                profile_url="https://x/alice",
                status=MatchStatus.rejected,
                confidence=0.0,
            ),
        ],
    )


def test_scan_to_csv() -> None:
    text = scan_to_csv(_scan())
    lines = text.strip().splitlines()
    assert lines[0].startswith("username,source_id,source_name")
    assert len(lines) == 3  # header + 2 results
    assert "github" in text and "deadbeef" in text


def test_csv_found_only() -> None:
    text = scan_to_csv(_scan(), found_only=True)
    assert len(text.strip().splitlines()) == 2  # header + 1 match


def test_write_csv_report(tmp_path) -> None:
    out = write_csv_report(_scan(), tmp_path / "r.csv")
    assert out.exists()
    assert "github" in out.read_text()


def test_csv_formula_injection_is_defanged() -> None:
    scan = UsernameScan(
        username="alice",
        results=[
            SourceResult(
                source_id="s",
                source_name="S",
                profile_url="https://s/alice",
                status=MatchStatus.found,
                confidence=0.9,
                evidence=PageEvidence(
                    requested_url="https://s/alice",
                    title='=HYPERLINK("http://evil")',
                ),
            )
        ],
    )
    text = scan_to_csv(scan)
    # the dangerous title must be prefixed with a single quote
    assert "'=HYPERLINK" in text
    assert ',=HYPERLINK' not in text and '"=HYPERLINK' not in text


def test_sanitize_cell() -> None:
    from tracelens.report.csv_report import sanitize_cell

    assert sanitize_cell("=cmd") == "'=cmd"
    assert sanitize_cell("+1") == "'+1"
    assert sanitize_cell("-1") == "'-1"
    assert sanitize_cell("@x") == "'@x"
    assert sanitize_cell("normal") == "normal"
    assert sanitize_cell(200) == 200
