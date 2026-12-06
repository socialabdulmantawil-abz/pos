# AI Session Handoff

Add the newest entry at the top.

## 2026-12-06: authentication foundation

- **Done:** Created and pushed branch `phase1/foundation-next`; added mandatory branch/commit/push/sync rules to AGENT.md and DEVELOPMENT_RULES.md; implemented login, logout, PIN change, lockout, expired-lock reset, and CSRF-protected session endpoints. All 12 Django tests pass on SQLite.
- **In progress:** PostgreSQL validation, role/permission enforcement, branch and employee APIs.
- **Problems:** Docker, PostgreSQL binaries, and PostgreSQL service are unavailable here. Schema/migrations have only been validated with SQLite.
- **Next:** Connect to a local PostgreSQL instance and rerun migration checks; then continue role and branch APIs. Load and verify the source product list before Month 1 exit.

## 2026-12-06: Month 1 foundation

- **Done:** Owner approved starting Month 1; initialized Git; created Python/Django 6.1 environment; scaffolded modular Django apps; added PostgreSQL and environment configuration; created initial migrations for business, branches, custom PIN user, products, units, barcodes, prices and audit log.
- **In progress:** Database setup and Month 1 authentication/API implementation.
- **Problems:** Docker is not installed or available in the current shell, so the PostgreSQL container could not be started. Initial migrations were validated with a temporary SQLite database and passed Django checks.
- **Next:** Complete PostgreSQL configuration, auth lockout/PIN flows, branch and employee APIs, then product and import APIs.

## 2026-12-06: planning

- **Done:** Reviewed every Markdown file and confirmed the rules, architecture, Month 1 scope, and build sequence.
- **In progress:** Waiting for owner approval of the proposed Month 1 project structure and implementation plan.
- **Problems:** Business-rule answers for accounting, e-wallet, utang, delivery, scale labels, discounts, and officers remain open.
- **Next:** Approve or revise the structure; then begin repository and environment setup only for Month 1.

## 2026-12-05: planning

- **Done:** blueprint and planning documents drafted.
- **Not started:** any code.
- **Next:** answer the open questions in docs/BUSINESS_RULES.md, then design the Month 1 schema.

## Entry template

## YYYY-MM-DD: topic

- **Done:**
- **In progress:**
- **Problems:**
- **Next:**
