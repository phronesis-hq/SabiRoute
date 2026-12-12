---
name: review-discipline
description: Review code changes for correctness, evidence, and regression risk before approving.
---

# Review discipline

- Read the diff first, then the surrounding code.
- Name concrete failure modes; avoid generic advice.
- Require tests or explicit evidence for every behaviour claim.
- Check error paths, empty inputs, and rollback/undo behaviour.
- Flag any secret, credential, or absolute host path in output.
- Keep findings ordered by severity with file and line references.
