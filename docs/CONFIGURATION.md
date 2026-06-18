# Configuration

All configuration is via environment variables prefixed `TRACELENS_` (plus the
conventional `ANTHROPIC_API_KEY`). Values can also be placed in a `.env` file in the
working directory. See [`.env.example`](../.env.example).

Settings are resolved in this order: explicit arguments → environment → `.env` →
defaults.

## HTTP / scanning

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRACELENS_USER_AGENT` | `TraceLens/1.0 (+...)` | User-Agent sent to sources. Honest by design. |
| `TRACELENS_TIMEOUT_SECONDS` | `12.0` | Overall per-request timeout. |
| `TRACELENS_CONNECT_TIMEOUT_SECONDS` | `6.0` | Connect timeout. |
| `TRACELENS_CONCURRENCY` | `20` | Max simultaneous source checks (1–200). |
| `TRACELENS_MAX_RETRIES` | `1` | Retries for transient (network) errors. |
| `TRACELENS_RETRY_BACKOFF_SECONDS` | `0.5` | Base backoff; doubles per attempt. |
| `TRACELENS_RATE_LIMIT_PER_HOST` | `4.0` | Max requests/sec per host (0 disables). |
| `TRACELENS_FOLLOW_REDIRECTS` | `true` | Follow HTTP redirects. |
| `TRACELENS_VERIFY_SSL` | `true` | Verify TLS certificates. |
| `TRACELENS_PROXY` | (none) | Optional proxy URL. |

## Caching & storage

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRACELENS_CACHE_ENABLED` | `true` | Enable the result cache. |
| `TRACELENS_CACHE_TTL_SECONDS` | `86400` | Result lifetime (0 = never expire). |
| `TRACELENS_CACHE_DIR` | platform cache dir | Where cached results live. |
| `TRACELENS_DATA_DIR` | platform data dir | Cases DB, schedules DB, audit log, evidence. |

## Evidence

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRACELENS_CAPTURE_EVIDENCE` | `true` | Capture `PageEvidence` per result. |
| `TRACELENS_CAPTURE_SCREENSHOTS` | `false` | Capture screenshots for matches (needs `[screenshots]`). |
| `TRACELENS_MAX_CONTENT_BYTES` | `2000000` | Upper bound considered when hashing/parsing bodies. |

## AI verification

| Variable | Default | Meaning |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | (none) | Enables the Claude verifier (needs `[ai]`). |
| `TRACELENS_AI_MODEL` | `claude-opus-4-8` | Model used for verification. |
| `TRACELENS_AI_EFFORT` | `high` | Reasoning effort: `low`/`medium`/`high`/`xhigh`/`max`. |
| `TRACELENS_AI_MAX_TOKENS` | `8000` | Max output tokens for a verdict. |

## API service

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRACELENS_API_KEYS` | (none) | Comma-separated keys. When empty, the API is unauthenticated. |
| `TRACELENS_API_RATE_LIMIT_PER_MINUTE` | `120` | Per-key request budget (0 disables). |

## Programmatic use

```python
from tracelens.config import Settings

settings = Settings(concurrency=50, cache_enabled=False)
# pass to scan_username(..., settings=settings)
```
