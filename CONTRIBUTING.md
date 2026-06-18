# Contributing to TraceLens

Thanks for helping make username intelligence more defensible. This guide covers the
development workflow and the two most common contributions: adding a source and fixing a
detection.

## Development setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,ai,api]"
```

## Quality gate

Every change must pass:

```bash
ruff check src tests        # lint
ruff format src tests       # (optional) format
mypy src/tracelens          # types — must be clean
pytest --cov=tracelens      # tests
```

CI runs the same checks on Python 3.11–3.13. The test suite is fully offline — network
calls are mocked with `respx`, the Anthropic and Playwright dependencies are stubbed, and
no test touches a real site.

## Adding a source

Sources are data, not code. Edit `src/tracelens/data/sources.json`:

1. Add an entry following [docs/CATALOG.md](docs/CATALOG.md). Choose the most robust
   detection strategy and set a realistic `reliability`.
2. Include a `known_present` handle (a real account) so health checks can verify it.
3. Validate locally:
   ```bash
   tracelens health --sources <your-id>                    # should be healthy
   tracelens username <known_present> --sources <your-id>  # should be found
   tracelens username definitely-not-a-real-user-xyz --sources <your-id>  # rejected/blocked
   ```
4. If you copy detection markers from another project (e.g. Sherlock, MIT-licensed),
   preserve that project's license notice with the reused material.

Prefer fewer, reliable sources over many flaky ones — false positives are the enemy.

## Fixing a detection / false positive

1. Reproduce with `tracelens username <handle> --sources <id> --confidence --no-cache`.
2. If the site changed its markers or status behavior, update the catalog entry.
3. If the site now blocks scanners or serves a challenge, the result should be `blocked`;
   if it's slipping through as `found`, consider adding a challenge marker in
   `sources.CHALLENGE_MARKERS` (keep markers distinctive to avoid false `blocked`s).
4. Add or adjust a test under `tests/`.

## Code conventions

- Public functions and methods are fully typed; mypy is run in strict-ish mode.
- Keep modules single-responsibility and the layering in
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) intact.
- New domain data goes through Pydantic models in `models.py` so it serialises cleanly.
- Optional dependencies must be imported lazily and raise `DependencyMissingError` when
  absent.

## Reporting issues

Use the issue tracker for bugs, false positives/negatives, and source requests. For false
positives, include the username, the source, and the `--confidence` output.

## Acceptable use

Contributions must not add stealth, evasion, access-control-bypass, or
credential-collection features. See [docs/ACCEPTABLE_USE.md](docs/ACCEPTABLE_USE.md).
