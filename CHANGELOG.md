# Changelog

All notable changes to TraceLens are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] — 2026-06-18

Closes the capability gaps identified against Sherlock while preserving the
curation-first, no-evasion stance.

### Added
- **Per-source request method, payload, and headers** (`request_method`,
  `request_payload`, `headers` on `SourceSpec`) — TraceLens can now probe sites
  that require `POST`/`PUT` with a JSON body or special headers, and `HEAD` for
  cheap status-only checks. `{username}` may now live in the URL *or* the payload.
- **Sherlock catalog importer** (`tracelens.sherlock_import`, CLI
  `tracelens import-sherlock`): convert a Sherlock `data.json` into the TraceLens
  catalog format so its full breadth (~480 sites) runs inside our engine
  (confidence, evidence, challenge detection, verification). `--catalog`
  auto-detects Sherlock-format files.
- **NSFW handling**: `nsfw` flag on sources, excluded by default, `--nsfw` to include.
- **Username variant expansion**: `{?}` in a username expands to `_`/`-`/`.`
  variants (Sherlock parity), each scanned and reported separately.
- **CSV export** (`--csv`, `tracelens.report.scan_to_csv`).
- Expanded the bundled catalog (Mastodon, OpenStreetMap, Codewars, Letterboxd,
  Trello, Roblox) to 43 curated sources.

### Security & correctness hardening
Found by a follow-up adversarial audit of the gap-closing work:
- **CSV/XLSX formula injection**: cells whose value starts with `= + - @` (tab/CR)
  — e.g. an attacker-controlled page title — are now escaped so they can't execute
  in Excel/Sheets.
- **HTML report XSS**: `profile_url`/`final_url`/`screenshot_path` are only emitted
  as links when they are `http(s)` (or a safe local path); `javascript:`/`data:`
  URLs from scanned pages or custom catalogs are rendered as inert text.
- **AI summary length cap** in reports (prevents a prompt-injected, multi-MB summary).
- **Detection fixes**: `response_url` now compares the final host *and* path (catches
  cross-host redirects); `message` detection no longer scores an unexpected 5xx as a
  spurious `possible`; `HEAD` request method is rejected for `message` detection
  (a body-less response would match every username).
- **HEAD honesty**: a `HEAD` match is capped at `possible` (its body can't be inspected
  for a challenge/soft-200); a 404 still rejects confidently.
- **Output-path safety**: per-username report filename suffixes collapse `..` and strip
  separators, so a username can never alter the target directory.
- **Cache correctness**: result-cache keys no longer lowercase the username, so a
  cached result for `johndoe` can't poison a case-sensitive lookup for `JohnDoe`.
- **API**: the `/v1/audit` `limit` is bounded (`1..1000`); the in-memory rate limiter
  buckets unauthenticated requests per client IP and no longer grows unbounded.

### Notes
- The browser-User-Agent "gap" is intentionally **not** closed by default
  (no-evasion stance); set `TRACELENS_USER_AGENT` if your authorized use requires it.

## [1.0.0] — 2026-06-17

First GA release. Implements the full product vision across all four roadmap
milestones: reliable discovery, evidence capture, AI-assisted verification, and the
hosted workflow.

### Added

**Reliable discovery (Milestone 1)**
- Versioned JSON **source catalog** (`catalog`, bundled `sources.json`) with per-source
  detection metadata and a reliability prior; custom catalogs merge over the bundled one.
- `SourceAdapter` supporting three detection strategies: `status_code`, `message`,
  `response_url`, plus username-format validation.
- **Anti-bot challenge detection** — challenge interstitials (even with HTTP 200) are
  reported as `blocked`, never as a false `found`.
- Transparent **confidence scoring** with analyst-readable signals, marker capping, and a
  low-reliability cap.
- **Source health checks** (`health`) that probe each source with known-present and
  synthetic-absent handles.
- TTL-bounded filesystem **result cache** (`cache`).
- Concurrency, per-host rate limiting, and transient-error retries in the scanner.

**Evidence capture (Milestone 2)**
- `PageEvidence`: title, canonical URL, Open Graph tags, SHA-256 content hash, redirect
  chain, latency, serving host.
- Optional **screenshot capture** via Playwright (`[screenshots]` extra), lazily loaded.
- Self-contained **HTML reports** (autoescaped) and **JSON reports**.
- Scan **diffing** (`diff`) for "what changed since last scan".

**AI-assisted verification (Milestone 3)**
- `HeuristicVerifier` — deterministic identity clustering, false-positive flagging, and
  summaries with no external dependency.
- `AnthropicVerifier` — Claude-backed (`claude-opus-4-8`) verification using constrained
  JSON output and adaptive thinking; falls back to the heuristic verifier automatically.

**Hosted workflow (Milestone 4)**
- SQLite **case workspace** (`cases`) — subjects, persisted scans, status, tags, notes.
- Append-only **audit log** (`audit`).
- **Scheduled re-checks** / monitoring (`scheduler`) with a daemon loop.
- **FastAPI service** (`api`, `[api]` extra) with API-key auth, per-key rate limiting, and
  endpoints for scanning, health, cases, schedules, and audit.

**Surfaces & tooling**
- A full **Typer CLI**: `username`, `sources`, `health`, `report`, `diff`, `cache`,
  `case`, `schedule`, `serve`, `version`.
- Environment-driven configuration (`Settings`, prefix `TRACELENS_`).
- Typed (`py.typed`), linted (ruff), type-checked (mypy), and tested (pytest, ~89%
  coverage) with CI.

[1.1.0]: https://github.com/allsmog/tracelens-osint/releases/tag/v1.1.0
[1.0.0]: https://github.com/allsmog/tracelens-osint/releases/tag/v1.0.0
