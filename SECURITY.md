# Security Policy

## Reporting a vulnerability

If you discover a security vulnerability in TraceLens, please report it privately via the
repository's security advisory feature (GitHub → Security → Report a vulnerability) rather
than opening a public issue. Include reproduction steps and the affected version. We aim to
acknowledge reports within a few business days.

## Scope

TraceLens is a defensive/investigative tool. Security-relevant areas include:

- **The HTTP API** (`tracelens.api`): authentication, per-key rate limiting, and input
  validation. The API runs unauthenticated only when `TRACELENS_API_KEYS` is unset, and it
  logs a warning in that mode — do not expose it without keys.
- **Report rendering** (`tracelens.report`): reports embed untrusted, attacker-
  influenced content (usernames, page titles, redirect URLs, detection markers).
  Defenses: HTML uses Jinja2 autoescaping and only emits `http(s)`/safe-local links in
  `href`s (so a `javascript:`/`data:` URL is shown as inert text, not a live link);
  CSV/XLSX cells starting with a formula trigger (`= + - @`, tab, CR) are escaped to
  prevent spreadsheet formula injection. Report-injection findings are in scope.
- **Local output paths**: the CLI writes reports to whatever `--report`/`--json-out`/
  `--csv`/`--xlsx` path you give it (username-derived suffixes are sanitized, but the
  directory is yours). When invoking the CLI from an automated/multi-tenant wrapper, do
  not pass an untrusted, caller-controlled base output path.
- **Evidence and SSRF surface**: TraceLens requests URLs derived from the (trusted) catalog
  with the username percent-encoded into the path. Custom catalogs (`--catalog`) are trusted
  input — only load catalogs you control.

## Handling of sensitive data

- TraceLens collects **no third-party credentials** and stores none.
- Local outputs (reports, evidence, screenshots, the cases database, the audit log) may
  contain sensitive investigation data. They are written under your data/cache directories
  and the default `.gitignore` excludes `reports/`, `evidence/`, `screenshots/`, and local
  data. Protect and dispose of these artifacts according to your own policy.

## Supported versions

The latest minor release receives security fixes.
