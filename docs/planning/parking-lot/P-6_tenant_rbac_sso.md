# P-6: Tenant RBAC, SSO, compliance pack

- **Status:** Accepted (2026-12-11, owner) — see `docs/planning/APPROVALS.md`
- **Date:** 2026-12-11
- **Phase:** 54 (parking lot P-6; catalog score 44)
- **Depends on:** phase 09 (auth and API keys), phase 17 (security hardening)
- **Why:** a single-operator gateway needs no roles. A multi-tenant deployment does. This spec adds roles, OIDC login, and an audit trail, without changing the routing path.
- **Non-goals:** no full identity provider; no compliance certification; no change to the client API-key path; no role that can write routing policy outside validated config.

## 1. Roles

| Role | Can |
|---|---|
| viewer | read admin endpoints |
| operator | viewer + manage keys, budgets, cooldowns |
| admin | operator + config changes through validated config |

Roles are enforced on the admin router; the client `/v1` path is unchanged.

## 2. SSO

- OIDC authorization-code flow; the IdP is configured, not built.
- A local admin fallback stays for bootstrap and recovery.

## 3. Audit

- Every admin write records actor, action, target, before/after digest, timestamp.
- Append-only; corrections supersede, never overwrite.

## 4. Acceptance

- Role enforcement on every admin route; a test proves viewer cannot write.
- OIDC login works against a test IdP; local fallback works.
- Audit rows are append-only and complete.
- The client `/v1` path is unchanged.

## 5. Owner decisions

- [ ] D-P6-A: three roles (viewer, operator, admin).
- [ ] D-P6-B: OIDC with a local admin fallback.
- [ ] D-P6-C: append-only audit of admin writes.

## 6. Build slices

1. Roles and enforcement.
2. OIDC login and fallback.
3. Audit trail.
