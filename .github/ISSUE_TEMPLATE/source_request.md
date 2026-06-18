---
name: Source request
about: Request a new source for the catalog
title: "[source] "
labels: source-request
---

**Site name & profile URL pattern**
e.g. Example — `https://example.com/{username}`

**How to detect a missing profile**
- Does it return HTTP 404 for missing users? (best)
- Or a distinctive "not found" message in the body?
- Or redirect away to an error page?

**A real handle that exists** (for health checks)
e.g. `example_user`

**Notes**
Does the site block automated requests or require a login? Roughly how reliable is it?
See [docs/CATALOG.md](../../docs/CATALOG.md) for the format.
