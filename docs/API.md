# TraceLens HTTP API

A FastAPI service exposing scanning, source health, the case workspace, scheduled
re-checks, and the audit log.

```bash
pip install 'tracelens[api]'
export TRACELENS_API_KEYS=key-one,key-two   # strongly recommended
tracelens serve --host 0.0.0.0 --port 8000
```

Interactive OpenAPI docs are served at `/docs`; the schema is at `/openapi.json`.

## Authentication & rate limiting

When `TRACELENS_API_KEYS` is set, every endpoint except `GET /health` requires a key,
passed as either header:

```
X-API-Key: key-one
Authorization: Bearer key-one
```

If no keys are configured the API runs **open** (development only) and logs a warning;
all requests are attributed to the `anonymous` actor. A per-key fixed-window rate limit
(`TRACELENS_API_RATE_LIMIT_PER_MINUTE`, default 120; 0 disables) returns `429` when
exceeded. Every data-changing call is written to the audit log.

## Endpoints

### Meta

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Liveness + version (no auth). |
| `GET` | `/v1/sources` | List the source catalog. |

### Scanning

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/v1/scan` | Run a scan. Body: `ScanRequest`. Persists the scan and returns a `UsernameScan`. |
| `GET` | `/v1/scans/{scan_id}` | Fetch a previously run scan. |
| `POST` | `/v1/scans/{scan_id}/verify` | Run verification on a stored scan. |
| `POST` | `/v1/health-check` | Probe sources. Body: `{sources?, categories?}`. |

`ScanRequest`:

```json
{
  "username": "alice",
  "sources": ["github", "gitlab"],
  "categories": null,
  "min_reliability": 0.8,
  "capture_evidence": true,
  "verify": true,
  "prefer_ai": true
}
```

### Cases

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/v1/cases` | Create a case. |
| `GET` | `/v1/cases` | List cases. |
| `GET` | `/v1/cases/{id}` | Fetch a case. |
| `PATCH` | `/v1/cases/{id}` | Update name/description/status/subjects/tags/notes. |
| `DELETE` | `/v1/cases/{id}` | Delete a case and its scans. |
| `POST` | `/v1/cases/{id}/scan` | Run a scan attached to a case. |
| `GET` | `/v1/cases/{id}/scans` | List the case's scans. |

### Schedules (monitoring)

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/v1/schedules` | Create a re-check schedule (`interval_seconds` ≥ 60). |
| `GET` | `/v1/schedules` | List schedules. |
| `DELETE` | `/v1/schedules/{id}` | Remove a schedule. |
| `POST` | `/v1/schedules/run-due` | Run all currently-due schedules now (returns recheck results with diffs). |

### Audit

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/v1/audit?limit=100` | Recent audit events. |

## Example

```bash
curl -s -X POST http://localhost:8000/v1/scan \
  -H "X-API-Key: key-one" -H "content-type: application/json" \
  -d '{"username":"vitalik","sources":["github","keybase"],"verify":true}' | jq '.summary'
```

## Running for real

For production, put the service behind a reverse proxy (TLS), set
`TRACELENS_API_KEYS`, choose an appropriate `TRACELENS_API_RATE_LIMIT_PER_MINUTE`, and
run with multiple workers, e.g.:

```bash
uvicorn 'tracelens.api:create_app' --factory --host 0.0.0.0 --port 8000 --workers 4
```

Scheduled re-checks run when something calls `POST /v1/schedules/run-due` (e.g. a cron
job) or via the in-process daemon (`tracelens.scheduler.run_scheduler_loop`).
