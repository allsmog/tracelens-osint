# Source Catalog

The catalog is a versioned JSON document describing the sources TraceLens knows how to
check and how to detect a profile on each. A curated catalog ships with the package at
`src/tracelens/data/sources.json`; you can merge your own on top with `--catalog`.

## Format

```json
{
  "version": "1.0.0",
  "updated": "2026-06-17",
  "description": "...",
  "sources": [
    {
      "id": "github",
      "name": "GitHub",
      "category": "development",
      "url_template": "https://github.com/{username}",
      "display_url_template": null,
      "detection": "status_code",
      "absent_status": [404],
      "present_markers": [],
      "absent_markers": [],
      "absent_url_markers": [],
      "username_regex": "^[a-zA-Z0-9](?:[a-zA-Z0-9]|-(?=[a-zA-Z0-9])){0,38}$",
      "known_present": "torvalds",
      "known_absent": null,
      "reliability": 0.97,
      "tags": ["code", "popular"],
      "notes": null
    }
  ]
}
```

### Fields

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Stable unique identifier. |
| `name` | yes | Human-readable name. |
| `category` | no | Grouping (e.g. `development`, `social`). Default `other`. |
| `url_template` | yes | URL to request. Must contain `{username}` unless the username is carried in `request_payload`. |
| `display_url_template` | no | Human-facing profile URL if it differs from `url_template` (e.g. an API endpoint is requested but the profile page is shown). |
| `detection` | no | `status_code` (default), `message`, or `response_url`. |
| `request_method` | no | `GET` (default), `HEAD`, `POST`, or `PUT`. `HEAD` is a cheap status-only check: with no body it can't be inspected for a challenge/soft-200, so a HEAD match is capped at `possible` (a 404 still rejects confidently). `HEAD` cannot be combined with `message` detection. `POST`/`PUT` for body-based existence APIs. |
| `request_payload` | no | JSON body for `POST`/`PUT`. `{username}` is substituted recursively. |
| `headers` | no | Per-source request headers (merged over the defaults). |
| `nsfw` | no | Marks an adult source. Excluded by default unless `--nsfw` / `include_nsfw`. |
| `absent_status` | no | Status codes meaning "no such profile". Default `[404]`. |
| `present_markers` | no | Substrings that, if present, indicate a profile exists (`message`). |
| `absent_markers` | no | Substrings that, if present, indicate no profile (`message`). |
| `absent_url_markers` | no | Substrings in the final URL indicating absence (`response_url`). |
| `username_regex` | no | If set, usernames that don't match are rejected without a request. |
| `known_present` | recommended | A real handle that exists — used by `tracelens health`. |
| `known_absent` | no | A handle known not to exist; otherwise one is generated. |
| `reliability` | no | Prior in `[0,1]`. Below 0.6, results are capped at "possible". Default 1.0. |
| `tags` | no | Free-form tags for filtering. |
| `notes` | no | Operator notes. |

## Detection strategies

- **`status_code`** — `2xx` (and not in `absent_status`) → present; a code in
  `absent_status` → absent. Best for sites that 404 cleanly.
- **`message`** — inspect the body for `present_markers` / `absent_markers`. A `2xx`
  page with no absent marker (and no present markers configured) is treated as a match;
  configured-but-missing present markers count against a match.
- **`response_url`** — inspect the final URL after redirects. An `absent_url_marker`
  hit, or a redirect away from the requested path, indicates absence.

Regardless of strategy, an anti-bot challenge page or a blocking status
(401/403/406/429/503) yields `blocked` (inconclusive), never a match.

## Adding a source

1. Pick the most robust detection strategy for the site (prefer a clean `status_code`
   404, then a stable `message` marker).
2. Add an entry with a `known_present` handle and a realistic `reliability`.
3. Verify it: `tracelens health --sources <your-id>` should report it healthy, and
   `tracelens username <known_present> --sources <your-id>` should be `found`.
4. If markers are copied from another project (e.g. Sherlock), preserve that project's
   license notice.

## Custom catalogs

```bash
tracelens username alice --catalog my-sources.json
```

The custom catalog is merged over the bundled one by `id`, so you can both add new
sources and override bundled ones (e.g. to bump a reliability prior or fix a marker).

## Importing from Sherlock

TraceLens keeps a small, curated default catalog on purpose — but when you need
breadth, you can run the entire [Sherlock](https://github.com/sherlock-project/sherlock)
site list inside the TraceLens engine (confidence scoring, evidence capture,
challenge detection, verification):

```bash
# Convert Sherlock's data.json to a TraceLens catalog...
tracelens import-sherlock path/to/sherlock/data.json -o sherlock-catalog.json
tracelens username alice --catalog sherlock-catalog.json

# ...or point --catalog straight at a Sherlock file (format auto-detected)
tracelens username alice --catalog path/to/sherlock/data.json
```

The converter maps Sherlock's `errorType` / `errorMsg` / `errorCode` / `regexCheck`
/ `urlProbe` / `request_method` / `request_payload` / `headers` / `isNSFW` onto
`SourceSpec`. Imported sources are **unvetted by TraceLens** and get a conservative
default reliability (`--reliability`, default 0.75), so they're scored cautiously
until you curate them. Detection markers from Sherlock are MIT-licensed; see
[THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md).
