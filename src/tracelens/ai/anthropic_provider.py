"""Claude-backed verification.

Sends a compact, evidence-only view of a scan to Claude and asks for a
structured verdict (identity clusters, false-positive flags, and a summary).
Uses constrained JSON output (``output_config.format``) so the response is
always parseable, adaptive thinking for judgement, and conservative prompting so
the model interprets evidence rather than inventing it.

Anthropic is an optional dependency (``pip install 'tracelens[ai]'``) and the
import is lazy, so the core install never requires it.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from tracelens.config import Settings, get_settings
from tracelens.errors import ConfigurationError, DependencyMissingError, VerificationError
from tracelens.logging import get_logger
from tracelens.models import (
    FalsePositiveFlag,
    IdentityCluster,
    UsernameScan,
    VerificationReport,
)

_logger = get_logger("ai.anthropic")

SYSTEM_PROMPT = (
    "You are a verification analyst for TraceLens, an evidence-grade username "
    "intelligence tool. You are given the results of scanning one username across "
    "many websites, with the evidence captured for each (HTTP status, page title, "
    "Open Graph metadata, and detection signals).\n\n"
    "Your job is interpretation, not discovery. Specifically:\n"
    "1. Cluster the matched profiles that most plausibly belong to the SAME person, "
    "citing the concrete shared evidence (recurring display names, bios, links).\n"
    "2. Flag likely FALSE POSITIVES — matches that rest on weak evidence, low-"
    "reliability sources, soft 404s, or landing pages.\n"
    "3. Write a short, defensible summary an analyst can paste into a report.\n\n"
    "Rules: Never invent evidence or facts not present in the input. Be calibrated "
    "and conservative — prefer 'possible' over 'confirmed' when evidence is thin. "
    "Only reference source ids that appear in the input. Confidence values are in "
    "[0,1]. Do not make claims about a real person's legal identity; these are "
    "investigative aids, not proof."
)

_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "clusters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "members": {"type": "array", "items": {"type": "string"}},
                    "confidence": {"type": "number"},
                    "rationale": {"type": "string"},
                    "shared_signals": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["label", "members", "confidence", "rationale", "shared_signals"],
                "additionalProperties": False,
            },
        },
        "false_positives": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "source_id": {"type": "string"},
                    "reason": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": ["source_id", "reason", "confidence"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "clusters", "false_positives"],
    "additionalProperties": False,
}


def _clamp(value: object, default: float = 0.5) -> float:
    try:
        return max(0.0, min(1.0, float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def build_payload(scan: UsernameScan) -> dict[str, object]:
    """Build the compact, evidence-only representation sent to the model."""
    interesting = [
        r
        for r in scan.results
        if r.is_match or r.status.value in ("blocked",)
    ]
    results = []
    for r in interesting:
        entry: dict[str, object] = {
            "source_id": r.source_id,
            "source_name": r.source_name,
            "category": r.category,
            "url": r.profile_url,
            "status": r.status.value,
            "confidence": round(r.confidence, 3),
            "reliability": r.reliability,
            "signals": [s.reason for s in r.signals],
        }
        if r.evidence is not None:
            entry["title"] = r.evidence.title
            entry["og_description"] = r.evidence.og_description
            entry["final_url"] = r.evidence.final_url
        results.append(entry)
    return {
        "username": scan.username,
        "totals": scan.summary(),
        "results": results,
    }


class AnthropicVerifier:
    """Verifier backed by the Anthropic Messages API."""

    name = "anthropic"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        if not self.settings.anthropic_api_key:
            raise ConfigurationError(
                "AnthropicVerifier requires an API key (set ANTHROPIC_API_KEY)."
            )
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - only without the extra
            raise DependencyMissingError("AI verification", "anthropic", "ai") from exc
        self._anthropic = anthropic
        self._client = anthropic.Anthropic(api_key=self.settings.anthropic_api_key)

    def _call(self, scan: UsernameScan) -> VerificationReport:
        payload = build_payload(scan)
        user_content = (
            "Analyze this TraceLens scan and return your structured verdict.\n\n"
            + json.dumps(payload, indent=2)
        )
        try:
            response = self._client.messages.create(  # type: ignore[call-overload]
                model=self.settings.ai_model,
                max_tokens=self.settings.ai_max_tokens,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_content}],
                thinking={"type": "adaptive"},
                output_config={
                    "format": {"type": "json_schema", "schema": _SCHEMA},
                    "effort": self.settings.ai_effort,
                },
            )
        except self._anthropic.APIError as exc:
            raise VerificationError(f"Anthropic API error: {exc}") from exc

        if response.stop_reason == "refusal":
            raise VerificationError("Model declined to analyze this scan (refusal).")

        text = next((b.text for b in response.content if b.type == "text"), None)
        if not text:
            raise VerificationError("Model returned no text content.")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise VerificationError(f"Model returned invalid JSON: {exc}") from exc

        return self._to_report(data, scan, model=response.model)

    def _to_report(
        self, data: dict[str, Any], scan: UsernameScan, *, model: str
    ) -> VerificationReport:
        valid_ids = {r.source_id for r in scan.results}

        clusters: list[IdentityCluster] = []
        for raw in data.get("clusters", []) or []:
            members = [m for m in raw.get("members", []) if m in valid_ids]
            if not members:
                continue
            clusters.append(
                IdentityCluster(
                    label=str(raw.get("label", "Identity cluster")),
                    members=members,
                    confidence=_clamp(raw.get("confidence")),
                    rationale=str(raw.get("rationale", "")) or None,
                    shared_signals=[str(s) for s in raw.get("shared_signals", []) or []],
                )
            )

        flags: list[FalsePositiveFlag] = []
        for raw in data.get("false_positives", []) or []:
            sid = str(raw.get("source_id", ""))
            if sid not in valid_ids:
                continue
            flags.append(
                FalsePositiveFlag(
                    source_id=sid,
                    reason=str(raw.get("reason", "")),
                    confidence=_clamp(raw.get("confidence")),
                )
            )

        return VerificationReport(
            summary=str(data.get("summary", "")) or None,
            clusters=clusters,
            false_positives=flags,
            provider=self.name,
            model=model,
        )

    async def verify(self, scan: UsernameScan) -> VerificationReport:
        # The Anthropic SDK call is synchronous; run it off the event loop.
        return await asyncio.to_thread(self._call, scan)
