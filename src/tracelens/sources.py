"""Source adapters: turn a :class:`SourceSpec` into a live profile check.

An adapter validates the username against the source's format, requests the
profile URL, applies the source's detection strategy to build evidence signals,
captures page evidence, and scores the result. All three detection strategies
from the catalog (``status_code``, ``message``, ``response_url``) are supported.
The adapter never raises for network/HTTP problems — it returns an ``error`` or
``blocked`` :class:`SourceResult` so one bad source can't sink a whole scan.
"""

from __future__ import annotations

import re
import time

import httpx

from tracelens import confidence as scoring
from tracelens.catalog import SourceSpec
from tracelens.confidence import (
    W_ABSENT_MARKER,
    W_HTTP_200,
    W_HTTP_ABSENT_STATUS,
    W_HTTP_OTHER,
    W_PRESENT_MARKER,
    W_REDIRECT_ABSENT,
)
from tracelens.evidence import extract_page_evidence
from tracelens.models import (
    DetectionMethod,
    EvidenceSignal,
    MatchStatus,
    PageEvidence,
    SignalCategory,
    SourceResult,
)

# HTTP statuses that mean "the site is blocking us", not "no such profile".
BLOCKED_STATUSES = frozenset({401, 403, 406, 429, 503})

# Distinctive markers of anti-bot / challenge interstitials. When a site serves
# one of these (often with HTTP 200), the response is not a real profile page, so
# the result is inconclusive (``blocked``) rather than a match — claiming a match
# off a challenge page would be a false positive.
CHALLENGE_MARKERS = (
    "just a moment...",
    "checking your browser before accessing",
    "enable javascript and cookies to continue",
    "attention required! | cloudflare",
    "verify you are human",
    "cf-browser-verification",
    "ddos protection by",
    "request unsuccessful. incapsula",
    "px-captcha",
    "captcha-delivery.com",
    "<title>client challenge</title>",
    "<title>access denied</title>",
)


def detect_challenge(text: str) -> str | None:
    """Return the matched challenge marker if ``text`` looks like an interstitial."""
    lowered = text.lower()
    return next((m for m in CHALLENGE_MARKERS if m in lowered), None)


def interpolate(obj: object, username: str) -> object:
    """Recursively substitute ``{username}`` into a request payload."""
    if isinstance(obj, str):
        return obj.replace("{username}", username)
    if isinstance(obj, dict):
        return {k: interpolate(v, username) for k, v in obj.items()}
    if isinstance(obj, list):
        return [interpolate(item, username) for item in obj]
    return obj


class SourceAdapter:
    """Checks one catalog source for a username."""

    def __init__(self, spec: SourceSpec) -> None:
        self.spec = spec
        self._username_re: re.Pattern[str] | None = (
            re.compile(spec.username_regex) if spec.username_regex else None
        )

    @property
    def id(self) -> str:
        return self.spec.id

    @property
    def name(self) -> str:
        return self.spec.name

    def username_allowed(self, username: str) -> bool:
        """Whether ``username`` satisfies this source's format constraint."""
        if self._username_re is None:
            return True
        return self._username_re.search(username) is not None

    def _result(
        self,
        username: str,
        *,
        status: MatchStatus,
        confidence: float,
        signals: list[EvidenceSignal],
        http_status: int | None = None,
        elapsed_ms: int | None = None,
        error: str | None = None,
        evidence: PageEvidence | None = None,
    ) -> SourceResult:
        return SourceResult(
            source_id=self.spec.id,
            source_name=self.spec.name,
            category=self.spec.category,
            profile_url=self.spec.display_url(username),
            status=status,
            confidence=confidence,
            reliability=self.spec.reliability,
            signals=signals,
            evidence=evidence,
            http_status=http_status,
            elapsed_ms=elapsed_ms,
            error=error,
        )

    async def check(
        self,
        client: httpx.AsyncClient,
        username: str,
        *,
        capture_evidence: bool = True,
    ) -> SourceResult:
        """Check the source and return a scored :class:`SourceResult`."""
        if not self.username_allowed(username):
            signal = EvidenceSignal(
                name="username_invalid_for_source",
                weight=-0.5,
                reason="Username does not match this source's accepted format.",
                category=SignalCategory.marker,
            )
            return self._result(
                username,
                status=MatchStatus.rejected,
                confidence=0.0,
                signals=[signal],
            )

        url = self.spec.request_url(username)
        extra_headers = self.spec.headers or None
        payload = interpolate(self.spec.request_payload, username)
        start = time.perf_counter()
        try:
            response = await client.request(
                self.spec.request_method, url, headers=extra_headers, json=payload
            )
        except httpx.TimeoutException as exc:
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return self._result(
                username,
                status=MatchStatus.error,
                confidence=0.0,
                signals=[],
                elapsed_ms=elapsed_ms,
                error=f"timeout: {exc}",
            )
        except httpx.HTTPError as exc:
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return self._result(
                username,
                status=MatchStatus.error,
                confidence=0.0,
                signals=[],
                elapsed_ms=elapsed_ms,
                error=str(exc) or exc.__class__.__name__,
            )

        elapsed_ms = int((time.perf_counter() - start) * 1000)

        blocked_reason: str | None = None
        if response.status_code in BLOCKED_STATUSES:
            blocked_reason = (
                f"Source returned HTTP {response.status_code}; it is rate-limiting "
                "or blocking automated requests. Result is inconclusive."
            )
        else:
            challenge = detect_challenge(response.text)
            if challenge is not None:
                blocked_reason = (
                    f"Source served an anti-bot challenge page (matched {challenge!r}); "
                    "the real profile page was not reachable. Result is inconclusive."
                )

        if blocked_reason is not None:
            signal = EvidenceSignal(
                name=f"blocked_http_{response.status_code}",
                weight=0.0,
                reason=blocked_reason,
                category=SignalCategory.http,
            )
            evidence = (
                extract_page_evidence(response, elapsed_ms=elapsed_ms)
                if capture_evidence
                else None
            )
            return self._result(
                username,
                status=MatchStatus.blocked,
                confidence=0.3,
                signals=[signal],
                http_status=response.status_code,
                elapsed_ms=elapsed_ms,
                evidence=evidence,
            )

        signals = self._detect(response)

        rel_signal = scoring.reliability_signal(self.spec.reliability)
        if rel_signal is not None:
            signals.append(rel_signal)

        conf, status = scoring.score(signals, reliability=self.spec.reliability)

        # A HEAD request returns no body, so we cannot inspect it for an anti-bot
        # challenge or a soft-200. Don't claim a *confirmed* match on status alone:
        # cap a HEAD match at "possible" and say why.
        if self.spec.request_method == "HEAD" and status == MatchStatus.found:
            status = MatchStatus.possible
            conf = min(conf, scoring.LOW_RELIABILITY_CAP)
            signals.append(
                EvidenceSignal(
                    name="head_status_only",
                    weight=0.0,
                    reason=(
                        "Status-only HEAD check; the page body was not inspected for a "
                        "challenge or soft-404. Confirm with a full GET."
                    ),
                    category=SignalCategory.http,
                )
            )

        evidence = (
            extract_page_evidence(response, elapsed_ms=elapsed_ms) if capture_evidence else None
        )

        return self._result(
            username,
            status=status,
            confidence=conf,
            signals=signals,
            http_status=response.status_code,
            elapsed_ms=elapsed_ms,
            evidence=evidence,
        )

    # --- detection strategies -------------------------------------------

    def _detect(self, response: httpx.Response) -> list[EvidenceSignal]:
        if self.spec.detection == DetectionMethod.message:
            return self._detect_message(response)
        if self.spec.detection == DetectionMethod.response_url:
            return self._detect_response_url(response)
        return self._detect_status_code(response)

    def _detect_status_code(self, response: httpx.Response) -> list[EvidenceSignal]:
        code = response.status_code
        if code in self.spec.absent_status:
            return [
                EvidenceSignal(
                    name=f"http_{code}_absent",
                    weight=W_HTTP_ABSENT_STATUS,
                    reason=f"Profile URL returned {code}, the source's not-found status.",
                    category=SignalCategory.http,
                )
            ]
        if 200 <= code < 300:
            return [
                EvidenceSignal(
                    name="http_200",
                    weight=W_HTTP_200,
                    reason=f"Profile URL returned {code}.",
                    category=SignalCategory.http,
                )
            ]
        return [
            EvidenceSignal(
                name=f"http_{code}",
                weight=W_HTTP_OTHER,
                reason=f"Profile URL returned an unexpected {code}.",
                category=SignalCategory.http,
            )
        ]

    def _detect_message(self, response: httpx.Response) -> list[EvidenceSignal]:
        text = response.text
        lowered = text.lower()
        signals: list[EvidenceSignal] = []

        found_absent = next(
            (m for m in self.spec.absent_markers if m.lower() in lowered), None
        )
        found_present = next(
            (m for m in self.spec.present_markers if m.lower() in lowered), None
        )

        if response.status_code in self.spec.absent_status:
            signals.append(
                EvidenceSignal(
                    name=f"http_{response.status_code}_absent",
                    weight=W_HTTP_ABSENT_STATUS,
                    reason=f"Returned {response.status_code}, the source's not-found status.",
                    category=SignalCategory.http,
                )
            )

        if found_absent is not None:
            signals.append(
                EvidenceSignal(
                    name="absent_marker",
                    weight=W_ABSENT_MARKER,
                    reason=f"Page contains a not-found marker: {found_absent!r}.",
                    category=SignalCategory.marker,
                )
            )
        if found_present is not None:
            signals.append(
                EvidenceSignal(
                    name="present_marker",
                    weight=W_PRESENT_MARKER,
                    reason=f"Page contains a profile marker: {found_present!r}.",
                    category=SignalCategory.marker,
                )
            )

        # Infer from the absence of markers, which is itself informative.
        if found_absent is None and found_present is None:
            if self.spec.present_markers:
                signals.append(
                    EvidenceSignal(
                        name="present_marker_missing",
                        weight=-0.3,
                        reason="Expected profile markers were not found on the page.",
                        category=SignalCategory.marker,
                    )
                )
            elif 200 <= response.status_code < 300:
                signals.append(
                    EvidenceSignal(
                        name="no_absent_marker",
                        weight=0.3,
                        reason="Page loaded successfully with no not-found marker present.",
                        category=SignalCategory.marker,
                    )
                )
            elif response.status_code not in self.spec.absent_status:
                # An unexpected non-2xx (e.g. 500) with no markers is not a
                # match — treat it as inconclusive-negative, not a bare 0.5.
                signals.append(
                    EvidenceSignal(
                        name=f"http_{response.status_code}",
                        weight=W_HTTP_OTHER,
                        reason=f"Returned an unexpected {response.status_code} with no markers.",
                        category=SignalCategory.http,
                    )
                )
        return signals

    def _detect_response_url(self, response: httpx.Response) -> list[EvidenceSignal]:
        final_url = str(response.url)
        lowered = final_url.lower()
        signals: list[EvidenceSignal] = []

        marker = next((m for m in self.spec.absent_url_markers if m.lower() in lowered), None)
        if marker is not None:
            signals.append(
                EvidenceSignal(
                    name="redirect_absent_marker",
                    weight=W_REDIRECT_ABSENT,
                    reason=f"Final URL matched a not-found redirect marker: {marker!r}.",
                    category=SignalCategory.redirect,
                )
            )
            return signals

        # Compare the originally-requested URL against the final URL by host AND
        # path — a cross-host redirect (different host, same path) must still
        # count as "redirected away", which a path-only check would miss.
        original = response.history[0].request.url if response.history else response.request.url

        def _norm(url: httpx.URL) -> tuple[str, str]:
            return (url.host, url.path.rstrip("/"))

        if response.history and _norm(response.url) != _norm(original):
            signals.append(
                EvidenceSignal(
                    name="redirected_away",
                    weight=W_REDIRECT_ABSENT,
                    reason=f"Request was redirected away to {final_url!r}, suggesting no profile.",
                    category=SignalCategory.redirect,
                )
            )
        elif 200 <= response.status_code < 300:
            signals.append(
                EvidenceSignal(
                    name="no_redirect",
                    weight=W_HTTP_200,
                    reason="Profile URL resolved without redirecting away.",
                    category=SignalCategory.redirect,
                )
            )
        elif response.status_code in self.spec.absent_status:
            signals.append(
                EvidenceSignal(
                    name=f"http_{response.status_code}_absent",
                    weight=W_HTTP_ABSENT_STATUS,
                    reason=f"Returned {response.status_code}, the source's not-found status.",
                    category=SignalCategory.http,
                )
            )
        return signals


def adapters_from_specs(specs: list[SourceSpec]) -> list[SourceAdapter]:
    """Build adapters for a list of specs."""
    return [SourceAdapter(spec) for spec in specs]
