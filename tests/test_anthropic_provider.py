from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from tracelens.ai import get_verifier, verify_scan
from tracelens.ai.anthropic_provider import AnthropicVerifier, build_payload
from tracelens.config import Settings
from tracelens.errors import VerificationError
from tracelens.models import MatchStatus, SourceResult, UsernameScan


def _scan() -> UsernameScan:
    return UsernameScan(
        username="alice",
        results=[
            SourceResult(
                source_id="github",
                source_name="GitHub",
                profile_url="https://github.com/alice",
                status=MatchStatus.found,
                confidence=0.9,
            ),
            SourceResult(
                source_id="x",
                source_name="X",
                profile_url="https://x/alice",
                status=MatchStatus.rejected,
                confidence=0.1,
            ),
        ],
    )


def _verifier_with_fake_response(response) -> AnthropicVerifier:
    settings = Settings(anthropic_api_key="test-key")
    verifier = AnthropicVerifier(settings)
    verifier._client = SimpleNamespace(
        messages=SimpleNamespace(create=lambda **kwargs: response)
    )
    return verifier


def _text_response(payload: dict, *, stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=json.dumps(payload))],
        stop_reason=stop_reason,
        model="claude-opus-4-8",
    )


def test_build_payload_includes_only_matches_and_blocked() -> None:
    payload = build_payload(_scan())
    ids = {r["source_id"] for r in payload["results"]}
    assert ids == {"github"}  # rejected excluded
    assert payload["username"] == "alice"
    assert payload["totals"]["found"] == 1


async def test_verify_maps_structured_output() -> None:
    payload = {
        "summary": "Consistent identity.",
        "clusters": [
            {
                "label": "Primary",
                "members": ["github", "ghost"],  # ghost is not a real source
                "confidence": 1.5,  # out of range -> clamped
                "rationale": "same avatar",
                "shared_signals": ["alice"],
            }
        ],
        "false_positives": [
            {"source_id": "github", "reason": "weak", "confidence": 0.4},
            {"source_id": "ghost", "reason": "ignored", "confidence": 0.9},
        ],
    }
    verifier = _verifier_with_fake_response(_text_response(payload))
    report = await verifier.verify(_scan())
    assert report.provider == "anthropic"
    assert report.model == "claude-opus-4-8"
    assert report.summary == "Consistent identity."
    # unknown member filtered, confidence clamped to 1.0
    assert report.clusters[0].members == ["github"]
    assert report.clusters[0].confidence == 1.0
    # false positive for unknown source filtered out
    assert [f.source_id for f in report.false_positives] == ["github"]


async def test_refusal_raises_verification_error() -> None:
    verifier = _verifier_with_fake_response(_text_response({}, stop_reason="refusal"))
    with pytest.raises(VerificationError):
        await verifier.verify(_scan())


async def test_invalid_json_raises_verification_error() -> None:
    bad = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="not json")],
        stop_reason="end_turn",
        model="claude-opus-4-8",
    )
    verifier = _verifier_with_fake_response(bad)
    with pytest.raises(VerificationError):
        await verifier.verify(_scan())


def test_get_verifier_prefers_anthropic_when_key_present() -> None:
    settings = Settings(anthropic_api_key="test-key")
    verifier = get_verifier(settings)
    assert verifier.name == "anthropic"


async def test_verify_scan_falls_back_to_heuristic(monkeypatch) -> None:
    class Failing:
        name = "anthropic"

        async def verify(self, scan):
            raise VerificationError("boom")

    monkeypatch.setattr("tracelens.ai.get_verifier", lambda *a, **k: Failing())
    settings = Settings(anthropic_api_key="test-key")
    report = await verify_scan(_scan(), settings=settings)
    assert report.provider == "heuristic"


def test_missing_api_key_raises() -> None:
    from tracelens.errors import ConfigurationError

    with pytest.raises(ConfigurationError):
        AnthropicVerifier(Settings(anthropic_api_key=None))
