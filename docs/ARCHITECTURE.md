# Architecture

TraceLens is a layered Python package. Each layer has a single responsibility and a
clean, typed boundary, so the CLI, the library, and the HTTP API all share the same
core.

```
                     ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
   surfaces          │   CLI (typer)│   │  API (FastAPI)│   │   library    │
                     └──────┬───────┘   └──────┬───────┘   └──────┬───────┘
                            └──────────────────┼──────────────────┘
                                               │
   orchestration        ┌─────────────────────▼─────────────────────┐
                        │  scanner  ·  health  ·  scheduler          │
                        └───┬─────────────┬───────────────┬─────────┘
                            │             │               │
   discovery & scoring   ┌──▼───┐    ┌────▼────┐     ┌────▼─────┐
                         │sources│    │confidence│     │ evidence │
                         └──┬───┘    └─────────┘     └──────────┘
                            │
   data                  ┌──▼─────┐   ┌──────┐   ┌──────────────┐
                         │catalog │   │cache │   │ cases / audit │
                         └────────┘   └──────┘   └──────────────┘

   interpretation      ┌─────────────────────────────────────────┐
                       │ ai (heuristic | anthropic)  ·  cluster   │
                       └─────────────────────────────────────────┘

   output              ┌──────────────────────┐
                       │ report (json | html) │   diff
                       └──────────────────────┘
```

## Modules

| Module | Responsibility |
| --- | --- |
| `models` | Pydantic domain models — the stable contract shared everywhere. |
| `config` | Environment-driven `Settings` (prefix `TRACELENS_`). |
| `errors` | Exception hierarchy rooted at `TraceLensError`. |
| `catalog` | Load/validate/select/merge source catalogs; `SourceSpec`. |
| `sources` | `SourceAdapter` — HTTP + detection (status/message/redirect) + challenge detection. |
| `confidence` | Transparent signal-summing scorer with reliability caps. |
| `evidence` | Extract `PageEvidence` (title, canonical, OG tags, content hash, redirects). |
| `scanner` | Orchestrate a scan: concurrency, per-host rate limiting, retries, caching, screenshots. |
| `cache` | TTL-bounded filesystem result cache. |
| `health` | Probe sources with known-present/known-absent handles to verify detection. |
| `cluster` | Deterministic identity clustering and false-positive primitives. |
| `ai` | Verification: `HeuristicVerifier` (always available) and `AnthropicVerifier` (Claude). |
| `diff` | Compare two scans of the same username. |
| `report` | JSON and self-contained HTML report rendering. |
| `cases` | SQLite case workspace (subjects, scans, status, tags, notes). |
| `audit` | Append-only JSON-lines audit log. |
| `scheduler` | Scheduled re-checks + a daemon loop. |
| `api` | FastAPI service with API-key auth and per-key rate limiting. |
| `screenshots` | Optional Playwright screenshot capture (lazy). |

## Key design decisions

**Confidence is transparent.** A result's score is a sum of signed `EvidenceSignal`s
against a 0.5 prior. Every number that moves the score is an analyst-readable signal.
This is the product promise — *defensible* evidence, not a black box.

**`blocked` is a first-class outcome.** Distinguishing "the site rejected the handle"
from "the site blocked us / served a challenge" is central. A challenge page (even one
returning HTTP 200) is reported as `blocked`, never `found`, so anti-bot interstitials
cannot become false positives.

**Detection is data-driven.** Sources live in a versioned JSON catalog, not in code.
Adding a source is a data change with a reliability prior and a known-present handle for
health checks.

**Optional dependencies degrade gracefully.** AI, the API, and screenshots are extras.
Their imports are lazy and missing-dependency paths raise a clear `DependencyMissingError`
naming the `pip install` that fixes it. The AI layer falls back from Claude to the
heuristic verifier automatically.

**Everything is serialisable.** A `UsernameScan` (including evidence and verification)
round-trips through JSON, which is what makes scans cacheable, persistable in cases,
diffable across time, and reportable.

## Data flow of a scan

1. `catalog.select(...)` resolves the chosen `SourceSpec`s.
2. `scanner.scan_username` builds one shared `httpx.AsyncClient` and, per source,
   checks the cache, then runs `SourceAdapter.check` under a concurrency semaphore and
   per-host rate limiter, retrying transient errors.
3. `SourceAdapter` validates the username format, requests the URL, detects
   challenge/blocked pages, applies the detection strategy to build signals, captures
   `PageEvidence`, and scores via `confidence.score`.
4. Cacheable results are written back; optional screenshots are captured for matches.
5. The assembled `UsernameScan` can be verified (`ai.verify_scan`), reported
   (`report.*`), diffed (`diff.diff_scans`), and stored (`cases.CaseStore`).
