"""Deterministic identity-clustering and false-positive primitives.

These functions provide a useful, dependency-free baseline for the verification
layer: they group corroborating matches, surface shared evidence (recurring
display-name tokens across page titles), and flag results that warrant analyst
caution. The AI verifier builds on the same ideas with richer judgement.
"""

from __future__ import annotations

import re

from tracelens.models import (
    FalsePositiveFlag,
    IdentityCluster,
    MatchStatus,
    SourceResult,
    UsernameScan,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Words that appear in titles/descriptions but carry no identity signal.
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "you", "your", "with", "are", "this", "that", "from",
        "profile", "user", "users", "page", "home", "official", "account", "online",
        "free", "best", "new", "view", "more", "see", "all", "com", "www", "http",
        "https", "github", "gitlab", "reddit", "twitter", "instagram", "facebook",
        "youtube", "twitch", "login", "sign", "join", "follow", "followers", "posts",
        "welcome", "not", "found", "error",
    }
)


def _evidence_text(result: SourceResult) -> str:
    if result.evidence is None:
        return ""
    parts = [
        result.evidence.title or "",
        result.evidence.og_title or "",
        result.evidence.og_description or "",
    ]
    return " ".join(parts)


def name_tokens(result: SourceResult) -> set[str]:
    """Extract candidate identity tokens from a result's captured evidence."""
    text = _evidence_text(result).lower()
    return {
        tok
        for tok in _TOKEN_RE.findall(text)
        if len(tok) >= 3 and tok not in _STOPWORDS
    }


def shared_tokens(results: list[SourceResult], username: str) -> list[str]:
    """Tokens that recur across two or more results' evidence.

    The username itself is always a shared signal when it shows up; recurring
    real-name tokens are strong corroboration that the profiles are the same
    person rather than coincidental handle reuse.
    """
    counts: dict[str, int] = {}
    uname = username.lower()
    for result in results:
        tokens = name_tokens(result)
        if uname in _evidence_text(result).lower():
            tokens = tokens | {uname}
        for tok in tokens:
            counts[tok] = counts.get(tok, 0) + 1
    shared = sorted((tok for tok, n in counts.items() if n >= 2), key=lambda t: (-counts[t], t))
    return shared


def cluster_results(scan: UsernameScan) -> list[IdentityCluster]:
    """Group matched results into confirmed and unconfirmed identity clusters."""
    confirmed = [r for r in scan.results if r.status == MatchStatus.found]
    possible = [r for r in scan.results if r.status == MatchStatus.possible]

    clusters: list[IdentityCluster] = []

    if confirmed:
        avg = sum(r.confidence for r in confirmed) / len(confirmed)
        shared = shared_tokens(confirmed, scan.username)
        # More corroborating sources => higher cluster confidence.
        corroboration = min(0.2, 0.04 * len(confirmed))
        clusters.append(
            IdentityCluster(
                label=f"Primary identity for '{scan.username}'",
                members=[r.source_id for r in confirmed],
                confidence=min(1.0, avg + corroboration),
                rationale=(
                    f"{len(confirmed)} source(s) returned a confirmed profile for this handle"
                    + (f"; shared evidence tokens: {', '.join(shared[:6])}." if shared else ".")
                ),
                shared_signals=shared[:10],
            )
        )

    if possible:
        avg_p = sum(r.confidence for r in possible) / len(possible)
        clusters.append(
            IdentityCluster(
                label=f"Unconfirmed candidates for '{scan.username}'",
                members=[r.source_id for r in possible],
                confidence=round(avg_p * 0.8, 4),
                rationale=(
                    f"{len(possible)} source(s) returned a plausible but unconfirmed match; "
                    "corroborate before relying on these."
                ),
                shared_signals=shared_tokens(possible, scan.username)[:10],
            )
        )
    return clusters


def detect_false_positives(scan: UsernameScan) -> list[FalsePositiveFlag]:
    """Flag matches that warrant caution before being treated as real."""
    flags: list[FalsePositiveFlag] = []
    for result in scan.results:
        if not result.is_match:
            continue

        if result.reliability < 0.6:
            flags.append(
                FalsePositiveFlag(
                    source_id=result.source_id,
                    reason=(
                        f"Low-reliability source (prior {result.reliability:.2f}); "
                        "a 200 response here often does not mean the profile exists."
                    ),
                    confidence=round(1.0 - result.reliability, 4),
                )
            )
            continue

        # Matched only on a bare HTTP 200 with no corroborating markers/evidence.
        positive = [s for s in result.signals if s.weight > 0]
        only_status = positive and all(s.category.value == "http" for s in positive)
        thin_evidence = result.evidence is None or result.evidence.title is None
        if result.status == MatchStatus.possible and only_status and thin_evidence:
            flags.append(
                FalsePositiveFlag(
                    source_id=result.source_id,
                    reason=(
                        "Match rests on an HTTP 200 alone with no page markers or title "
                        "captured; could be a soft 404 or landing page."
                    ),
                    confidence=0.5,
                )
            )
    return flags
