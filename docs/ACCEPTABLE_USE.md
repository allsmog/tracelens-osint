# Acceptable Use Policy

TraceLens is built to make *legitimate* investigation easier — to reduce false
positives and produce defensible evidence — without enabling abuse. Using
TraceLens means agreeing to use it only for permitted purposes.

## Permitted uses

- Trust & safety investigations
- Fraud prevention and investigation
- Threat intelligence
- Journalism and research
- Brand protection
- Authorized security work (with permission / scope)
- Personal review of your own accounts and footprint

## Prohibited uses

You must **not** use TraceLens for:

- Harassment, stalking, or intimidation of any person
- Doxxing or publishing private information to enable harm
- Illegal surveillance or monitoring
- Credential abuse, account takeover, or unauthorized access
- Evading access controls, rate limits, bot protections, or terms of service
- Targeting individuals based on protected characteristics
- Any activity that is unlawful in your jurisdiction or the subject's

## How the design enforces these principles

TraceLens is built so the easy path is the responsible one:

- **No credential collection.** TraceLens never asks for, stores, or transmits
  third-party credentials.
- **No access-control bypass.** It requests only public profile URLs. When a site
  blocks automated access or serves an anti-bot challenge, TraceLens reports the
  result as `blocked` (inconclusive) rather than working around the control.
- **No stealth or evasion features.** The default User-Agent honestly identifies
  TraceLens. There is no proxy-rotation, CAPTCHA-solving, or fingerprint-spoofing
  machinery.
- **Honest confidence.** Scores are transparent and conservative; low-reliability
  sources are capped, and challenge pages never count as matches.
- **Auditability.** The hosted API records an append-only audit log of actions, and
  rate limits are enforced per key.

## Results are aids, not proof

Confidence scores, clusters, and AI assessments are **investigative aids**, not proof
of a real person's identity. Corroborate findings through appropriate channels before
taking any consequential action. TraceLens does not decide legality or authorization —
that responsibility remains with you.

## Reporting misuse or false positives

False positives degrade everyone's results. Report detection problems and removal
requests through the project's issue tracker. If you become aware of misuse of a
TraceLens deployment you operate, take appropriate action under your own policies.
