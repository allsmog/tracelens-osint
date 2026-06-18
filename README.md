<div align="center">

# 🔎 TraceLens

### Evidence-grade username intelligence — OSINT that scores, explains, and defends every match.

**Find a username across the web, then answer the hard questions discovery tools ignore:
is it really the same person, why is this match high or low confidence, which sources are
reliable right now, and what evidence backs it up?**

[![CI](https://github.com/allsmog/tracelens-osint/actions/workflows/ci.yml/badge.svg)](https://github.com/allsmog/tracelens-osint/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-1.1.0-blueviolet.svg)](CHANGELOG.md)
[![Type checked: mypy](https://img.shields.io/badge/mypy-clean-2a6db2.svg)](pyproject.toml)
[![Ruff](https://img.shields.io/badge/lint-ruff-261230.svg)](pyproject.toml)

</div>

**TraceLens** is an open-source **username OSINT** and **digital-footprint** tool for trust &
safety, fraud, threat-intelligence, journalism, brand-protection, and authorized security work.
It is not another raw username scraper — it owns the layer *after* discovery: **verification,
evidence, source reliability, and reporting**. Where a typical username search returns a pile of
"maybe" links, TraceLens returns **confidence-scored, source-aware, defensible evidence**.

> Think *"Sherlock, but evidence-grade"* — with confidence scoring, captured evidence, source
> health checks, anti-bot challenge detection, AI-assisted verification, and clean reports.
> It can even [import the entire Sherlock catalog](#-bring-sherlocks-breadth) and run it through
> its own engine. See [TraceLens vs Sherlock](#-tracelens-vs-sherlock).

---

## Table of contents

- [Why TraceLens](#-why-tracelens)
- [TraceLens vs Sherlock](#-tracelens-vs-sherlock)
- [Install](#-install)
- [Quickstart](#-quickstart)
- [What a defensible result looks like](#-what-a-defensible-result-looks-like)
- [How it works](#-how-it-works)
- [CLI reference](#-cli-reference)
- [Library usage](#-library-usage)
- [AI-assisted verification](#-ai-assisted-verification)
- [HTTP API](#-http-api)
- [Source catalog & Sherlock import](#-source-catalog)
- [Configuration](#-configuration)
- [Acceptable use](#-acceptable-use)
- [FAQ](#-faq)
- [Contributing](#-contributing)
- [License & acknowledgements](#-license--acknowledgements)

---

## ⭐ Why TraceLens

Existing username-OSINT tools are great at *discovery* but weak at *judgment*. TraceLens is built
to reduce false positives and produce output an analyst can stand behind:

- 🎯 **Confidence scoring, not yes/no.** Every result is a calibrated score in `[0,1]` with the
  exact signed signals behind it — transparent, never a black box.
- 🧾 **Evidence capture.** Page title, canonical URL, Open Graph metadata, a **SHA-256 content
  hash**, redirect chain, latency, and serving host — so a finding is reproducible and defensible.
- 🩺 **Source-health aware.** Probe sources with known handles to see which are healthy, broken,
  or blocking *right now* — instead of trusting a stale site list.
- 🛡️ **Never lies when blocked.** Anti-bot challenge pages (even HTTP 200 ones) are reported as
  `blocked`, never as a false `found`. A Cloudflare interstitial can't masquerade as a match.
- 🤖 **AI-assisted verification.** Cluster likely-same-person profiles, flag false positives, and
  summarize evidence with Claude — with a deterministic fallback that needs no API key.
- 📄 **Clean reports.** JSON, CSV, XLSX, and a self-contained, timestamped HTML report.
- 🌐 **CLI, library, and HTTP API.** Plus a case workspace, audit log, and scheduled re-checks.
- 🧩 **Bring your own sources** — or import the whole Sherlock catalog (~480 sites).

**Who it's for:** trust & safety analysts, fraud investigators, threat-intelligence teams,
journalists & researchers, brand-protection teams, and authorized security testers.

## 🆚 TraceLens vs Sherlock

[Sherlock](https://github.com/sherlock-project/sherlock) is excellent prior art and great at
breadth. TraceLens targets *fidelity* — fewer bad hits and defensible output. (Detection metadata
for several bundled sources is derived from Sherlock under its MIT license; see
[`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md).)

| | TraceLens | Sherlock |
|---|---|---|
| Result model | **Confidence score + status** (`found`/`possible`/`rejected`/`blocked`) | Binary (`Claimed`/`Available`) |
| Why a match scored that way | **Explicit signed evidence signals** | — |
| Evidence captured | **Title, canonical, OG tags, SHA-256, redirects, latency** | Response text (debug) |
| Anti-bot challenge pages | **Detected → `blocked`** (no false match) | Narrow WAF fingerprints (body only) |
| Low-reliability sources | **Capped to `possible`** | Trusted at face value |
| Identity clustering & false-positive flags | **Yes** (heuristic + AI) | — |
| Reports | **JSON / CSV / XLSX / HTML** | CSV / XLSX |
| Case workspace, audit log, scheduled re-checks, HTTP API | **Yes** | — |
| Site breadth | 43 curated **+ import all of Sherlock** | ~480 built-in |
| Request methods | GET / HEAD / POST / PUT | GET / HEAD / POST / PUT |

**Honest take:** Sherlock often finds *more* accounts (more sites + a browser User-Agent).
TraceLens is built for *precision and defensibility*, and can ingest Sherlock's breadth to get
both. TraceLens deliberately ships **no evasion features** (it identifies itself honestly); set
`TRACELENS_USER_AGENT` if your authorized engagement requires otherwise.

## 📦 Install

```bash
pip install tracelens                 # core CLI + library
pip install 'tracelens[ai]'           # + Claude-backed verification
pip install 'tracelens[api]'          # + the FastAPI service
pip install 'tracelens[screenshots]'  # + Playwright screenshot capture
pip install 'tracelens[xlsx]'         # + Excel (.xlsx) report export
pip install 'tracelens[all]'          # everything
```

From source:

```bash
git clone https://github.com/allsmog/tracelens-osint.git
cd tracelens-osint
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,ai,api]"
tracelens --help
pytest
```

## 🚀 Quickstart

```bash
# Search a username across the reliable source catalog
tracelens username vitalik

# Explain every signal behind each score
tracelens username vitalik --confidence

# Machine-readable / saved outputs
tracelens username vitalik --json
tracelens username vitalik --json-out scans/vitalik.json
tracelens username vitalik --csv scans/vitalik.csv

# Evidence-grade HTML report
tracelens username vitalik --report reports/vitalik.html

# AI-assisted verification (identity clusters, false-positive flags, summary)
tracelens username vitalik --verify

# Narrow the scan
tracelens username vitalik --sources github,gitlab,keybase
tracelens username vitalik --categories development --min-reliability 0.8

# Check which sources are actually healthy right now
tracelens health
```

## 🧾 What a defensible result looks like

```
                  TraceLens results for 'torvalds'
┏━━━━━━━━━━━━━┳━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Source      ┃ Category    ┃ Status ┃ Conf. ┃ Profile URL              ┃
┡━━━━━━━━━━━━━╇━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ GitHub      │ development │ found  │  0.85 │ https://github.com/...   │
│ Keybase     │ development │ found  │  0.85 │ https://keybase.io/...   │
│ Hacker News │ community   │ found  │  0.80 │ https://news.yc.../...   │
└─────────────┴─────────────┴────────┴───────┴──────────────────────────┘
Found: 3   Possible: 0   Rejected: 0   Blocked: 0   Errors: 0

GitHub — found (0.85)
  +0.35 · Profile URL returned 200.
Keybase — found (0.85)
  +0.35 · Page contains a profile marker: '"basics"'.
```

**Status meanings:** `found` (strong evidence), `possible` (plausible, unconfirmed), `rejected`
(no profile), `blocked` (the site is rate-limiting, blocking, or serving an anti-bot challenge —
*inconclusive, never a false match*), `error`.

## 🧠 How it works

```mermaid
flowchart LR
    U[username] --> C[catalog<br/>select sources]
    C --> S[scanner<br/>concurrency · rate limit · retries · cache]
    S --> A[source adapter<br/>GET/HEAD/POST · detection]
    A --> CH{challenge /<br/>blocked?}
    CH -- yes --> B[status: blocked]
    CH -- no --> D[detect: status_code /<br/>message / response_url]
    D --> E[capture evidence<br/>title · canonical · OG · sha256]
    E --> SC[confidence engine<br/>signed signals + reliability cap]
    SC --> R[(UsernameScan)]
    R --> V[AI / heuristic verification<br/>clusters · false positives]
    R --> O[reports: JSON · CSV · XLSX · HTML]
    R --> ST[cases · audit · scheduled re-checks · API]
```

Confidence is a **transparent sum of signed evidence signals** against a neutral prior, with two
guardrails: low-reliability sources can't reach `found` on thin evidence, and **anti-bot challenge
pages are reported as `blocked`, not `found`**. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 🖥️ CLI reference

| Command | Purpose |
| --- | --- |
| `tracelens username <name>` | Scan & score a username (`--json` `--report` `--json-out` `--csv` `--xlsx` `--sources` `--categories` `--min-reliability` `--nsfw` `--verify` `--confidence` `--no-cache` `--no-evidence` `--screenshots` `--catalog`). Use `{?}` for `_`/`-`/`.` variants. |
| `tracelens sources` | List the source catalog (`--category`, `--json`) |
| `tracelens import-sherlock <data.json> -o <out.json>` | Convert a Sherlock catalog to TraceLens format |
| `tracelens health` | Probe sources with known handles to verify detection still works |
| `tracelens report <scan.json> -o out.html` | Render an HTML report from a saved scan |
| `tracelens diff <old.json> <new.json>` | Show what changed between two scans |
| `tracelens cache info \| clear` | Inspect or clear the result cache |
| `tracelens case create \| list \| show \| scan \| delete` | Investigation case workspace |
| `tracelens schedule add \| list \| remove \| run-due` | Scheduled re-checks / monitoring |
| `tracelens serve` | Run the HTTP API (`--host`, `--port`) |
| `tracelens version` | Print the version |

## 🐍 Library usage

```python
import asyncio
from tracelens import scan_username
from tracelens.ai import verify_scan
from tracelens.report import write_html_report

async def main():
    scan = await scan_username("vitalik", sources=["github", "gitlab", "keybase"])
    scan.verification = await verify_scan(scan)          # Claude if configured, else heuristic
    print(scan.summary())                                # {'found': 3, 'possible': 0, ...}
    for r in scan.matches:
        print(r.source_name, r.status.value, round(r.confidence, 2))
    write_html_report(scan, "reports/vitalik.html")

asyncio.run(main())
```

## 🤖 AI-assisted verification

The verification layer *interprets* evidence — it doesn't do raw discovery. It clusters profiles
that likely belong to the same identity (citing shared evidence), flags likely false positives,
and writes an analyst-readable summary.

With `ANTHROPIC_API_KEY` set and the `[ai]` extra installed, TraceLens uses **Claude
(`claude-opus-4-8`)** with constrained JSON output for a structured, reliable verdict. **Without a
key it transparently falls back to a deterministic heuristic verifier** — so verification always
works, offline and free.

```bash
export ANTHROPIC_API_KEY=sk-ant-...
tracelens username vitalik --verify
```

## 🌐 HTTP API

```bash
pip install 'tracelens[api]'
export TRACELENS_API_KEYS=key-one,key-two      # require auth (recommended)
tracelens serve --host 0.0.0.0 --port 8000
```

`POST /v1/scan`, manage investigations at `/v1/cases`, run health checks at `/v1/health-check`,
schedule monitors at `/v1/schedules`, and read the audit log at `/v1/audit`. Interactive OpenAPI
docs are served at `/docs`. API-key auth and per-key rate limiting are built in. See
[docs/API.md](docs/API.md).

## 📚 Source catalog

The bundled catalog ([`src/tracelens/data/sources.json`](src/tracelens/data/sources.json)) is a
**curated set of reliable sources** with explicit detection metadata and a reliability prior per
source. Bring your own and merge it on top:

```bash
tracelens username alice --catalog my-sources.json
```

Sources support `GET`/`HEAD`/`POST`/`PUT` with per-source payloads and headers, so body-based
existence APIs work too. See [docs/CATALOG.md](docs/CATALOG.md) for the format and how to add one.

### 🧩 Bring Sherlock's breadth

Need coverage? Run the entire **Sherlock** site list (~480 sources) through the TraceLens engine —
confidence scoring, evidence, challenge detection, and all:

```bash
tracelens import-sherlock sherlock/data.json -o sherlock-catalog.json
tracelens username alice --catalog sherlock-catalog.json
# --catalog also auto-detects a raw Sherlock data.json
```

## ⚙️ Configuration

All settings are environment variables prefixed `TRACELENS_` (plus the conventional
`ANTHROPIC_API_KEY`). See [`.env.example`](.env.example) and
[docs/CONFIGURATION.md](docs/CONFIGURATION.md). Common ones:

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRACELENS_CONCURRENCY` | `20` | Max simultaneous source checks |
| `TRACELENS_RATE_LIMIT_PER_HOST` | `4.0` | Max requests/sec per host |
| `TRACELENS_CACHE_TTL_SECONDS` | `86400` | Result cache lifetime |
| `TRACELENS_API_KEYS` | (none) | Comma-separated API keys for the service |
| `ANTHROPIC_API_KEY` | (none) | Enables the Claude verifier |

## 🛡️ Acceptable use

TraceLens is intended for legitimate investigation, trust & safety, fraud prevention, threat
intelligence, journalism, brand protection, and authorized security work.

**Do not use TraceLens for harassment, stalking, doxxing, illegal surveillance, credential abuse,
or evading access controls.** It collects no credentials, bypasses no access controls, and ships
no stealth or evasion features. Confidence scores and AI assessments are investigative aids, not
proof of identity — corroborate before acting. See [docs/ACCEPTABLE_USE.md](docs/ACCEPTABLE_USE.md).

## ❓ FAQ

**Is TraceLens a Sherlock alternative?**
It's complementary. Sherlock is discovery-first and broad; TraceLens is verification-first and
evidence-grade — and it can [import Sherlock's catalog](#-bring-sherlocks-breadth) to get both.

**Does it need an API key or paid service?**
No. The full CLI, library, evidence capture, reports, and a deterministic verifier work with no
key. An optional Anthropic API key upgrades verification to Claude.

**Why is a result `blocked` instead of `found`?**
The site rate-limited us, returned a blocking status, or served an anti-bot challenge page. That's
inconclusive — TraceLens reports it honestly instead of guessing a match.

**Can it scan many usernames or variants?**
Yes — use `{?}` in a username for `_`/`-`/`.` variants, or call `scan_username` in a loop.

**What Python versions are supported?**
Python 3.11, 3.12, and 3.13.

## 🤝 Contributing

Contributions — especially new reliable sources and false-positive fixes — are welcome. See
[CONTRIBUTING.md](CONTRIBUTING.md). The test suite is fully offline (network mocked), and CI runs
ruff, mypy, and pytest on Python 3.11–3.13. Security policy: [SECURITY.md](SECURITY.md).

## 📄 License & acknowledgements

MIT — see [LICENSE](LICENSE). Detection metadata for several bundled sources is derived from the
MIT-licensed [Sherlock Project](https://github.com/sherlock-project/sherlock); its notice is
preserved in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

<div align="center">

**Keywords:** username OSINT · username search · username enumeration · find accounts by username ·
social media reconnaissance · digital footprint · people search · threat intelligence · trust &
safety · fraud investigation · brand protection · Sherlock alternative · Python OSINT tool

⭐ If TraceLens is useful, consider starring the repo.

</div>
