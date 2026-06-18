from __future__ import annotations

import httpx
import pytest
import respx

from tracelens.catalog import SourceSpec
from tracelens.models import MatchStatus
from tracelens.sources import SourceAdapter


async def _check(spec: SourceSpec, username: str, *, capture_evidence: bool = True):
    adapter = SourceAdapter(spec)
    async with httpx.AsyncClient(follow_redirects=True) as client:
        return await adapter.check(client, username, capture_evidence=capture_evidence)


@respx.mock
async def test_status_code_found() -> None:
    spec = SourceSpec(id="s", name="S", url_template="https://s.test/{username}")
    respx.get("https://s.test/u").mock(return_value=httpx.Response(200, text="<title>U</title>"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.found
    assert result.http_status == 200
    assert result.evidence is not None and result.evidence.title == "U"


@respx.mock
async def test_status_code_absent() -> None:
    spec = SourceSpec(id="s", name="S", url_template="https://s.test/{username}")
    respx.get("https://s.test/u").mock(return_value=httpx.Response(404, text="Not Found"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.rejected


@respx.mock
async def test_message_absent_marker() -> None:
    spec = SourceSpec(
        id="r",
        name="R",
        url_template="https://r.test/{username}",
        detection="message",
        absent_markers=["nobody goes by that name"],
    )
    respx.get("https://r.test/u").mock(
        return_value=httpx.Response(200, text="Sorry, nobody goes by that name")
    )
    result = await _check(spec, "u")
    assert result.status == MatchStatus.rejected


@respx.mock
async def test_message_no_absent_marker_is_match() -> None:
    spec = SourceSpec(
        id="r",
        name="R",
        url_template="https://r.test/{username}",
        detection="message",
        absent_markers=["nobody goes by that name"],
    )
    respx.get("https://r.test/u").mock(return_value=httpx.Response(200, text="welcome u"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.found


@respx.mock
async def test_message_present_marker() -> None:
    spec = SourceSpec(
        id="k",
        name="K",
        url_template="https://k.test/{username}",
        detection="message",
        present_markers=['"name": "OK"'],
        absent_markers=["NOT_FOUND"],
    )
    respx.get("https://k.test/u").mock(return_value=httpx.Response(200, text='{"name": "OK"}'))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.found


@respx.mock
async def test_message_present_marker_missing_is_rejected() -> None:
    spec = SourceSpec(
        id="k",
        name="K",
        url_template="https://k.test/{username}",
        detection="message",
        present_markers=['"name": "OK"'],
    )
    respx.get("https://k.test/u").mock(return_value=httpx.Response(200, text="{}"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.rejected


@respx.mock
async def test_response_url_absent_marker() -> None:
    spec = SourceSpec(
        id="vk",
        name="VK",
        url_template="https://vk.test/{username}",
        detection="response_url",
        absent_url_markers=["404.php"],
    )
    respx.get("https://vk.test/u").mock(
        return_value=httpx.Response(302, headers={"location": "https://vk.test/404.php"})
    )
    respx.get("https://vk.test/404.php").mock(return_value=httpx.Response(200, text="gone"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.rejected


@respx.mock
async def test_response_url_no_redirect_is_match() -> None:
    spec = SourceSpec(
        id="vk",
        name="VK",
        url_template="https://vk.test/{username}",
        detection="response_url",
    )
    respx.get("https://vk.test/u").mock(return_value=httpx.Response(200, text="profile"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.found


@respx.mock
async def test_response_url_cross_host_redirect_is_rejected() -> None:
    # Absent profile redirects to a *different host*, same path — a path-only
    # check would miss this; the host+path comparison must catch it.
    spec = SourceSpec(
        id="x", name="X", url_template="https://x.test/{username}", detection="response_url"
    )
    respx.get("https://x.test/u").mock(
        return_value=httpx.Response(302, headers={"location": "https://other.test/u"})
    )
    respx.get("https://other.test/u").mock(return_value=httpx.Response(200, text="login"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.rejected


@respx.mock
async def test_message_unexpected_5xx_is_not_possible() -> None:
    # A 500 with no markers must not become a spurious 0.5 "possible".
    spec = SourceSpec(
        id="m",
        name="M",
        url_template="https://m.test/{username}",
        detection="message",
        absent_markers=["no such user"],
    )
    respx.get("https://m.test/u").mock(return_value=httpx.Response(500, text="error"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.rejected


@respx.mock
async def test_blocked_status() -> None:
    spec = SourceSpec(id="s", name="S", url_template="https://s.test/{username}")
    respx.get("https://s.test/u").mock(return_value=httpx.Response(429, text="slow down"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.blocked
    assert result.http_status == 429


@respx.mock
async def test_network_error_is_error_status() -> None:
    spec = SourceSpec(id="s", name="S", url_template="https://s.test/{username}")
    respx.get("https://s.test/u").mock(side_effect=httpx.ConnectError("boom"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.error
    assert result.error


@respx.mock
async def test_username_regex_rejected_without_request() -> None:
    spec = SourceSpec(
        id="s",
        name="S",
        url_template="https://s.test/{username}",
        username_regex="^[a-z]+$",
    )
    route = respx.get("https://s.test/BAD1")
    result = await _check(spec, "BAD1")
    assert result.status == MatchStatus.rejected
    assert result.confidence == 0.0
    assert not route.called


@respx.mock
async def test_low_reliability_caps_status() -> None:
    spec = SourceSpec(
        id="w",
        name="W",
        url_template="https://w.test/{username}",
        reliability=0.4,
    )
    respx.get("https://w.test/u").mock(return_value=httpx.Response(200, text="ok"))
    result = await _check(spec, "u")
    assert result.status == MatchStatus.possible  # capped from found


@pytest.mark.parametrize("capture", [True, False])
@respx.mock
async def test_capture_evidence_toggle(capture: bool) -> None:
    spec = SourceSpec(id="s", name="S", url_template="https://s.test/{username}")
    respx.get("https://s.test/u").mock(return_value=httpx.Response(200, text="<title>U</title>"))
    result = await _check(spec, "u", capture_evidence=capture)
    assert (result.evidence is not None) == capture


@respx.mock
async def test_challenge_page_is_blocked_not_found() -> None:
    spec = SourceSpec(id="s", name="S", url_template="https://s.test/{username}")
    respx.get("https://s.test/u").mock(
        return_value=httpx.Response(200, text="<title>Just a moment...</title>")
    )
    result = await _check(spec, "u")
    assert result.status == MatchStatus.blocked


def test_detect_challenge() -> None:
    from tracelens.sources import detect_challenge

    assert detect_challenge("<h1>Just a moment...</h1>") == "just a moment..."
    assert detect_challenge("normal page about cloudflare products") is None
