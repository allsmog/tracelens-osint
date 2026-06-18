---
name: False positive / false negative
about: A source reported the wrong result for a username
title: "[detection] "
labels: detection
---

**Source**
Which source id (e.g. `instagram`)?

**Username & expected result**
The handle and whether it should be `found` or `rejected`.

**Actual result**
Paste the `--confidence` output:
`tracelens username <handle> --sources <source-id> --confidence --no-cache`

**Notes**
Has the site changed its not-found behavior, started blocking, or added an anti-bot
challenge? Anything that would help fix the catalog entry.
