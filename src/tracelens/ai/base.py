"""Verifier interface and the deterministic heuristic implementation.

A :class:`Verifier` turns a :class:`UsernameScan` into a
:class:`VerificationReport` (identity clusters, false-positive flags, and an
analyst-readable summary). The heuristic verifier needs no API key and is always
available; the Anthropic verifier adds genuine judgement when configured.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from tracelens.cluster import cluster_results, detect_false_positives
from tracelens.models import (
    FalsePositiveFlag,
    IdentityCluster,
    UsernameScan,
    VerificationReport,
)


@runtime_checkable
class Verifier(Protocol):
    """Protocol for verification backends."""

    name: str

    async def verify(self, scan: UsernameScan) -> VerificationReport: ...


def build_summary(
    scan: UsernameScan,
    clusters: list[IdentityCluster],
    flags: list[FalsePositiveFlag],
) -> str:
    """Compose a concise, analyst-readable narrative for a scan."""
    s = scan.summary()
    parts: list[str] = [
        f"Scanned {s['total']} source(s) for '{scan.username}': "
        f"{s['found']} confirmed, {s['possible']} possible, "
        f"{s['rejected']} rejected, {s['blocked']} blocked, {s['error']} error(s)."
    ]

    strongest = scan.matches[:5]
    if strongest:
        listed = ", ".join(f"{r.source_name} ({r.confidence:.2f})" for r in strongest)
        parts.append(f"Strongest matches: {listed}.")
    else:
        parts.append("No confirmed or possible matches were found.")

    primary = next((c for c in clusters if c.label.startswith("Primary")), None)
    if primary and primary.shared_signals:
        parts.append(
            "Corroborating evidence across sources includes: "
            f"{', '.join(primary.shared_signals[:6])}."
        )

    if flags:
        flagged = ", ".join(f.source_id for f in flags)
        parts.append(f"{len(flags)} result(s) flagged for caution: {flagged}.")

    if s["blocked"]:
        parts.append(
            f"{s['blocked']} source(s) blocked automated checks; those results are inconclusive."
        )
    return " ".join(parts)


class HeuristicVerifier:
    """A deterministic, dependency-free verifier.

    Produces real clustering and false-positive analysis from captured evidence
    without any external service — the always-available baseline and fallback.
    """

    name = "heuristic"

    async def verify(self, scan: UsernameScan) -> VerificationReport:
        clusters = cluster_results(scan)
        flags = detect_false_positives(scan)
        summary = build_summary(scan, clusters, flags)
        return VerificationReport(
            summary=summary,
            clusters=clusters,
            false_positives=flags,
            provider=self.name,
            model=None,
        )
