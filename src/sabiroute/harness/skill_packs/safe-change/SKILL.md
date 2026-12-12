---
name: safe-change
description: Make small, reversible changes with explicit blast-radius checks.
---

# Safe change

- Prefer the smallest diff that proves the point.
- Touch only files named in the plan; stage explicitly, never everything.
- Preserve existing behaviour unless the task says otherwise.
- Run formatting, lint, type checks, and targeted tests before finishing.
- If a step fails, stop and report the failure instead of working around it silently.
