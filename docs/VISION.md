# TraceLens Vision

## One-Line Thesis

TraceLens turns username intelligence from a raw list of possible profiles into confidence-scored, source-aware, defensible evidence.

## Why This Exists

Existing username OSINT tools are great at discovery, but weak at judgment. They often return a pile of links and leave the analyst to answer the hard questions:

- Is this the same person or a false positive?
- Which sources are stale, broken, blocked, or unreliable?
- What concrete evidence supports the match?
- Can this finding be reproduced later?
- Can the result be shared as a clean report?

TraceLens should own the layer after discovery: verification, evidence, reliability, and reporting.

## Product Positioning

TraceLens is:

- Sherlock-compatible in spirit.
- Evidence-first in output.
- Source-health aware by default.
- AI-assisted where judgment is required.
- Useful as a CLI first, API and team workflow later.

TraceLens is not:

- A doxxing tool.
- A social scraping evasion platform.
- A raw data broker.
- A clone that only adds more sites.

## Initial User

The first user is a technical investigator who already understands OSINT tools but wants fewer bad hits and more defensible output:

- trust and safety analyst
- fraud analyst
- threat intelligence analyst
- journalist or researcher
- brand protection analyst
- authorized security investigator

## MVP

The first useful version should:

1. Search a username across a small, reliable source set.
2. Return normalized results with confidence scores.
3. Explain the evidence signals behind each score.
4. Track source health and false-positive markers.
5. Export JSON and HTML reports.
6. Preserve enough timestamps and metadata for repeatability.

## AI Usage

AI should be used for interpretation, not basic scanning.

Good AI jobs:

- cluster profiles that likely belong to the same identity
- summarize corroborating evidence
- flag likely false positives
- compare bios, avatars, links, names, and writing-style hints
- produce an analyst-readable report

Bad AI jobs:

- deciding legality or authorization
- bypassing site access controls
- inventing evidence
- replacing deterministic source checks

## Product Wedges

### Phase 1: CLI

```bash
tracelens username alice
tracelens username alice --json
tracelens username alice --report reports/alice.html
```

### Phase 2: Evidence Layer

- screenshots
- page title and canonical URL capture
- source health checks
- historical re-checks
- confidence tuning per source

### Phase 3: AI Layer

- identity clusters
- false-positive reasoning
- report summaries
- source reliability explanations

### Phase 4: Team/API Product

- case workspace
- audit logs
- scheduled monitoring
- API access
- evidence exports
- integrations for trust and safety, fraud, and threat intelligence teams

## Success Metrics

Early open-source metrics:

- installs
- stars
- repeat CLI usage
- report exports
- source contributions
- false-positive reports closed

Product metrics:

- verified matches per scan
- false-positive reduction
- evidence report exports
- scheduled re-checks
- team workspaces created

## Guardrails

TraceLens should make legitimate investigation easier without encouraging abuse.

Guardrails to build early:

- clear acceptable-use policy
- rate limits in hosted versions
- audit logs for team/API plans
- no credential collection
- no bypassing access controls
- no stealth or harassment-oriented features
