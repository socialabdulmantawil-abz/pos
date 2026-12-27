# AI Session Handoff

Add the newest entry at the top.

## 2026-12-27: Expo cashier shell validation

- **Done:** Started `phase6/mobile-pos-validation` from updated `main` at
  `fbd909d` and carried forward the tablet/payment documentation commit. Added
  the Expo cashier shell, API client, ESLint setup, and npm lockfile in commit
  `1629df5`. The current UI covers sign-in, branch selection, product search,
  server quotes, and manual cash, GCash, Maya, and card payments.
- **Validation:** Expo lint, `tsc --noEmit`, and Android `expo export` pass.
  Added the active-branch field to the API type and changed the search ref to
  React Native's `TextInputInstance`. No tablet or printer was available for
  runtime testing.
- **Gaps:** Offline sale storage and sync, customer display, manager mode,
  utang, delivery, and printer integration are not implemented in this shell.
- **Review:** `web-dashboard/` is an untracked copy of `manager-app/` source
  with a default Next.js README. Do not include it until its intended role is
  clear.
- **Next:** Review the cashier UI against the tablet prompt, then implement
  the remaining required flows in phases. The branch was pushed to origin at
  `4b4cfdd` and the local branch matches its remote.

## 2026-12-27: frontend validation and backend payment methods

- **Done:** Created `phase6/frontend-validation` from fetched `origin/main`
  (`4d161d7`). Committed the sales migration test setup fix as `71d43a9` and
  named cash, GCash, Maya, and card tender support as `b60d006`.
- **Validation:** All 107 Django tests passed against in-memory SQLite.
  `manager-app` lint and production build passed after `npm ci`.
  `web-dashboard` lint and production build passed. Next.js warned that the
  root lockfile was selected as the workspace root.
- **Blocked:** `mobile-pos` has no installed Expo toolchain or lockfile. Online
  dependency installation did not complete, and offline installation failed
  because the local cache lacks `throat@5.0.0`. Mobile lint, TypeScript, and
  device checks remain pending.
- **Review:** `web-dashboard` duplicates `manager-app` source. All 36 source
  paths match after line-ending normalization, while its README is still the
  default Next.js template. Keep it out of commits until its purpose is clear.
- **Next:** Decide whether `web-dashboard` is needed, obtain a working source
  for the Expo dependencies, then validate mobile and commit the remaining
  documentation and app work. The current branch is two local commits ahead
  of `origin/main`; it has not been pushed.

## 2026-12-27: mobile/tablet POS prompt

- **Done:** Added `docs/MOBILE_TABLET_POS_PROMPT.md` with the user's cashier,
  manager, payment, offline, and customer-display requirements and references
  to the three supplied tablet mockups. Linked it from the README. The prompt's
  instruction to inspect, report, and wait for approval remains in place.
- **Validation:** Reviewed the prompt and documentation links; implementation
  was not started.
- **Next:** When POS implementation is requested, inspect the current repo and
  report existing functionality, gaps, and a phased plan before coding.

## 2026-12-22: product catalog CRUD UI

- **Done:** Added a guided three-step product form styled after Employee 201
  onboarding, category selection, core details, package/barcode, pricing,
  cost, VAT/discount and active state. Added product detail/edit/duplicate
  routes, a New product table action, and activate/deactivate actions. The new
  atomic catalog API writes the product, base/case units, barcode, prices and
  cost versions in one transaction. Historical price and cost records are
  appended only when values change; product deactivation preserves history.
- **Validation:** Django system/migration checks, TypeScript, ESLint, and
  `git diff --check` passed. No model migration is needed. Automated tests were
  not run.
- **Problems:** Price changes are restricted by existing price permissions;
  cost changes are owner-only. Product case conversion updates retain the
  existing unit record and price history.
- **Next:** Review the product workflows in the signed-in UI and commit/push
  this coherent change on `phase5/product-crud-ui`.

## 2026-12-22: Employee 201 file module

- **Done:** Added business-scoped employee profiles, draft onboarding,
  Philippine contact/government number format checks, HR/owner-only profile and
  document APIs, redacted field-name audit history, private DB-backed document
  uploads, profile completion, separate POS access editing, and employee
  list/profile/edit UI. The HR “Onboard employee” button opens the 201 form.
  Ending employment disables the POS account. After owner approval, migration
  `accounts.0003` was applied to configured Neon `neondb`.
- **Validation:** `manage.py check`, `makemigrations --check --dry-run`, and
  TypeScript `tsc --noEmit`, ESLint, and `git diff --check` passed. Migration
  state shows 0003 applied; employee profile relation query succeeded for the
  current records. Unauthenticated list request returns 401 as expected.
- **Problems:** The privacy notice refers to the business's designated privacy
  contact and retention schedule, which the business must configure. Profile
  and document access are restricted in the app; profile fields are not
  separately encrypted by this feature.
- **Next:** Reload the employee page and verify onboarding through the signed-in
  UI. Automated test suite was not run.

## 2026-12-21: stock-count migration applied

- **Done:** Merged PR #17 and applied `inventory.0004_stock_counts` to Neon
  production after explicit approval. Tested the migration on disposable
  production-derived branch `stock-count-migration-test-20261221`, created
  snapshot `pre-stock-count-migration-20261221`, and deleted the disposable
  branch after validation. Production now records migration 0004 as applied,
  retains 50 products, and has zero stock-count records.
- **Validation:** The disposable branch migration completed successfully;
  `showmigrations inventory` reports 0004 applied; the 16 inventory tests pass
  against in-memory SQLite; and production still contains 50 products with
  zero stock counts and count lines.
- **Problems:** There is no stock-count UI yet.
- **Next:** Implement stock transfers and expiry tracking (expiry rules remain
  deferred until owner confirmation).

## 2026-12-21: stock counts API

- **Done:** Implemented draft/edit/post stock counts on `phase3/stock-counts`:
  `POST /api/v1/inventory/counts` snapshots all active products at draft time;
  `GET /api/v1/inventory/counts` and `GET /api/v1/inventory/counts/{id}` list
  or show counts; `PATCH /api/v1/inventory/counts/{id}` updates counted
  base-unit quantities; and `POST /api/v1/inventory/counts/{id}/post` posts a
  complete count atomically and idempotently. Owners, assigned-branch managers,
  and assigned-branch stock clerks can draft, edit, and post. Products with no
  prior branch movements are initialized as opening stock; later counts post
  nonzero variances as adjustments linked to the count line. Added
  `StockCount`/`StockCountLine` models, migration `inventory.0004_stock_counts`,
  inventory movement linkage, and tests. Recorded owner-approved count rules
  in the decision log and business rules.
- **Validation:** 96 Django tests passed against in-memory SQLite (16 inventory
  tests); Django checks and `makemigrations --check --dry-run` pass.
- **Problems:** Migration `inventory.0004_stock_counts` is on the working branch
  only and has not been applied to Neon production. There is no stock-count UI
  yet.
- **Next:** Review and merge the stock-count branch, test and apply the
  migration to Neon only after explicit approval, then implement stock
  transfers and expiry tracking (expiry rules remain deferred until owner
  confirmation).

## 2026-12-13: stock-receiving migration applied

- **Done:** Confirmed the stock-receiving backend was merged in PR #15. Tested
  `inventory.0003_stockreceipt_stockreceiptline_and_more` on a disposable
  branch cloned from Neon production, then applied it to production after
  explicit approval using a direct connection. Verified the migration is
  recorded, both receipt tables exist, the receipt table is empty, and the
  existing 50 products remain.
- **Problems:** None. The disposable migration-test branch was deleted after
  validation with owner approval.
- **Next:** Record stock only from actual receiving documents or a verified
  physical count. The receiving API has no UI; transfers, counts, and expiry
  tracking remain follow-up work.

## 2026-12-13: stock-receiving API

- **Done:** Implemented `POST /api/v1/inventory/receipts` and receipt
  list/detail endpoints. Owners and managers assigned to the branch can record
  supplier/reference and received unit cost, with quantities in configured
  product units converted to base units. Receipt creation, inventory balances,
  and movement history are atomic and idempotent. Received costs are receipt
  snapshots; they do not update catalog `UnitCost`. Added receipt models and
  migration, tests, and business/architecture documentation. Production was
  inspected read-only: 50 products, product units, unit costs, and barcodes;
  100 prices; no inventory balances/movements, customers, or sales.
- **Validation:** 91 Django tests passed against in-memory SQLite; the
  inventory-specific suite has 11 tests. Django checks,
  `makemigrations --check --dry-run`, and `git diff --check` pass.
- **Problems:** This adds a backend API only; there is no receiving UI.
  An initial test invocation picked up the configured Neon connection; it was
  stopped, and its `test_neondb` database was removed with owner approval.
  Production `neondb` has no receiving tables and was not migrated.
- **Next:** Review/create a PR when GitHub permissions allow. Apply the
  migration to Neon only after explicit approval, then enter stock from actual
  receiving records or a physical count. Lot/expiry tracking remains deferred.

## 2026-12-06: Neon production migrations applied

- **Done:** After explicit owner approval, applied all pending Django
  migrations to `production` using the direct Neon connection. First tested
  the same migration plan on the existing production-derived
  `migration-test-20261206` branch. `showmigrations --plan` confirms every
  migration is applied on production. Verified that the business, branch,
  owner, 50 products, and 50 barcodes remain; sales, inventory balances, and
  customers are still empty.
- **Problems:** None. No application data existed in the new sales, credit, or
  inventory tables to backfill.
- **Next:** Continue checkout follow-up work. The pushed backend branch has no
  PR yet because the active GitHub token cannot create pull requests. Do not
  rerun migrations unless Django reports pending work.

## 2026-12-06: checkout payment and offline policies approved

- **Done:** Implemented local backend changes on
  `phase2/payment-discounts-offline` for cash/e-wallet split tenders,
  product-tagged Senior Citizen/PWD discounts with keyed-ID minimization,
  internal non-fiscal receipt data, signed branch catalogs, idempotent offline
  sale sync, and oversell flags. Weekly-capped BNPC discounts and utang are
  blocked offline; statutory product-tagged discounts remain available from
  the signed catalog. Added protections so stock clerks cannot configure
  product discount tags. All 87 Django tests, `npm run build`,
  `makemigrations --check --dry-run`, and `git diff --check` pass. At the time
  of this entry, the migrations were still unapplied; see the newer entry
  above for the production migration result.
- **In progress:** Commit `1d53d13` is pushed to
  `phase2/payment-discounts-offline`. PR creation was attempted but GitHub
  rejected it because the active token lacks permission to create pull
  requests; no PR exists.
- **Problems:** The Next.js/Tauri lane app, Dexie outbox, and printer UI do not
  exist in this repository; this work provides backend protocol support only.
  Rotating Django's signing key while offline outboxes contain sales can make
  their signed catalogs unusable.
- **Next:** Create a PR after pull-request permission is available, then review
  and merge it. Do not rerun already-applied migrations unless Django reports
  pending work; the offline client and receipt-printing work remain follow-up
  tasks.

## 2026-12-06: scope confirmed for scale and deferred areas

- **Done:** Owner confirmed no further product-list review or loading is needed
  now. Additional checkout rules are deferred. Weighing-scale and delivery
  confirmations are deferred until the physical setup and operating procedure
  are available.
- **Problems:** None.
- **Next:** When the store is ready to test, confirm whether the scale prints
  barcode labels and whether delivery is handled by store riders with a fee.
  Keep scale, delivery, and additional checkout rules deferred until their
  setup or implementation is ready.

## 2026-12-06: branch inventory ledger

- **Done:** Confirmed cash-only sales were merged in PR #11 and the branch-level
  inventory ledger and atomic sale deductions were merged in PR #12. The owner
  approved base-unit stock, owner/manager opening and adjustment movements,
  product-unit conversion on sales, and blocking sales below zero. The
  inventory migration remains unapplied to Neon. Validation passed with 79
  Django tests, `npm run build`, and `makemigrations --check --dry-run`.
- **In progress:** Review and merge of the deferred setup decisions in PR #13.
- **Problems:** None.
- **Next:** Continue with the next approved task after PR #13 is merged. Do not
  apply migrations to Neon without explicit approval.

## 2026-12-06: cash-only sales recording

- **Done:** Confirmed the customer credit ledger was merged in PR #10 and
  started `phase2/sales-persistence` from the updated `origin/main`. Reused
  checkout price calculation for a cash-only sale API that persists immutable
  line snapshots, cash received, and computed change. This was merged in PR
  #11. Discounts, receipts, non-cash tenders, and offline sync remain deferred.
  All 69 Django tests pass; `npm run build` and
  `makemigrations --check --dry-run` pass.
- **In progress:** Inventory ledger implementation.
- **Problems:** None.
- **Next:** Add branch stock tracking and atomic sale deductions. Do not apply
  sales or credit migrations to Neon without explicit approval.

## 2026-12-06: customer credit ledger

- **Done:** Implemented business-scoped customer and credit-account records,
  one-month and four-week repayment schedules, loan issuance and payment APIs,
  earliest-installment allocation, owner/manager permissions, assigned-branch
  checks, same-business cross-branch repayments, request idempotency, the 75%
  aggregate-open-principal repayment gate, compounding 15% increases after
  fully on-time repayment, and one-time 15% overdue reductions with a new-loan
  block until overdue balances are settled. The credit migration is local only
  and has not been applied to Neon. Added focused ledger tests, corrected the
  credit-summary API's missing timezone import, and verified 64 Django tests,
  `npm run build`, and `makemigrations --check --dry-run`.
- **In progress:** Complete; merged in PR #10.
- **Problems:** None.
- **Next:** Keep the credit migration unapplied to Neon without explicit
  approval.

## 2026-12-06: checkout pricing foundation

- **Done:** Started Month 2 on `phase2/checkout-core`. Added authenticated
  checkout price quotes with branch-specific price precedence, effective-date
  filtering, aggregated duplicate product lines, decimal quantity support,
  and wholesale pricing only from quantity 25. Added tested utang policy
  helpers for the 75% repayment gate and compounding 15% increases after each
  fully repaid on-time loan, starting at PHP 20,000 without a cap. Updated
  Month 1 scope to reflect the owner-approved 50-product initial catalog and
  recorded deferred decisions.
- **Problems:** This is a quote/policy foundation only: sales persistence,
  customer credit ledgers/installments, payments, discounts, receipts/tax, and
  offline sync remain unimplemented or deferred.
- **Next:** Run full validation, review and merge the checkout-core branch,
  then decide when customer credit records and payment behavior should be
  implemented.
## 2026-12-06: wholesale and utang decisions

- **Done:** Approved wholesale minimum quantity of 25. Approved utang terms:
  full payment within one month or four weekly installments, 75% of the prior
  balance paid before new utang, a PHP 20,000 initial limit, and a 15% limit
  increase for on-time payment. Approved deferring BIR/VAT until operations
  begin. Updating the 50 loaded wholesale prices and the import subset to
  minimum quantity 25.
- **Problems:** None.
- **Next:** Verify category names and the 25-unit wholesale floor. Then decide
  whether to load the remaining 250 products or continue deferring import until
  the real catalog is finalized.

## 2026-12-06: first 50 production products loaded

- **Done:** Provisioned Neon production business `My Grocery Store` / code
  `MAIN BRANCH`, created the first owner account and main branch, and loaded
  the first 50 rows from `philippine_grocery_top_300_products.csv`. Neon now
  has 50 products, 50 barcodes, 50 retail prices, 50 wholesale prices, and 50
  unit costs. The wholesale minimum quantity is 1. Categories were inferred
  into Rice and Grains, Baking and Flour, Noodles and Pasta, and Canned Goods.
  Automated spot checks matched 30 of 30 records. Added
  `philippine_grocery_first_50.csv` and retained the 300-row source file.
- **Problems:** No remaining code problems. The Month 1 source-load exit test
  remains incomplete until all approved products are loaded.
- **Next:** Review the 50 loaded products and categories, then decide whether
  to load the next batch or wait for the owner's confirmed source list.

## 2026-12-06: product CSV import

- **Done:** Implemented owner-only CSV preview and commit APIs for products,
  categories, base units, barcodes, retail/wholesale prices, case units, and
  unit costs. Preview reports row-numbered errors without saving; commit
  revalidates and saves atomically. Added `products_template.csv`. Added import
  tests; 41 Django tests pass, no migrations are pending, and `npm run build`
  passes. Committed `ff5a912` and pushed `phase1/product-import`.
- **Problems:** Real product loading is blocked until the source list is
  provided.
- **Next:** Review and merge the import branch, load and spot-check the owner's
  real product list, then run the Month 1 exit test and approve progression.

## 2026-12-06: catalog and price APIs

- **Done:** Implemented category, product, unit, barcode, barcode lookup, and
  price-history APIs with business scoping, role enforcement, duplicate
  protection, and owner-authorized price permissions. Added 36 passing Django
  tests, confirmed no migration changes, and passed `npm run build`. Committed
  the implementation as `68b4e36` and pushed branch `phase1/catalog-api`.
- **Problems:** None.
- **Next:** Review and merge the catalog branch, then implement the spreadsheet
  product import preview and commit flow. Real product loading remains blocked
  until the owner provides the source list.

## 2026-12-06: role, branch, and employee APIs

- **Done:** Implemented and tested role-protected employee and branch APIs,
  including business scoping, CSRF protection, PIN reset, branch assignment,
  owner/HR restrictions, and cross-business isolation. Added 27 passing Django
  tests and confirmed no pending migrations. Committed the implementation as
  `e194c89` and pushed branch
  `phase1/roles-branch-employee-api` to GitHub.
- **Problems:** None.
- **Next:** Review and merge the working branch, then begin Month 1 product,
  category, unit, barcode, and price APIs. Do not start import or screens until
  the product API exit requirements pass.

## 2026-12-06: Neon production migration

- **Done:** Created manual snapshot `pre-django-migrations-20261206`
  (`snap-curly-wave-bdj2cw28`, expires 2026-12-13 16:00 UTC), restored it to a
  disposable branch and verified the restored database was queryable, then
  removed that branch. Applied all Django migrations to Neon `production` with
  a direct connection; `showmigrations` reports all applied. Django's pooled
  connection reads PostgreSQL 18.7 and 23 migration records; `npm run build`,
  `makemigrations --check --dry-run`, and `/admin/login/` (HTTP 200) pass.
  Production had no app tables before migration and still has no user or
  product records. The migration-test branch expires 2026-12-13 15:30 UTC.
- **Problems:** None.
- **Next:** Continue Month 1 role/permission enforcement and branch/employee
  APIs.

## 2026-12-06: Neon migration testing

- **Done:** Created schema-only Neon branch `migration-test-20261206`
  (`br-sparkling-poetry-bdkf09l5`, expires 2026-12-13). Applied all Django
  migrations using a direct connection; all 3 discovered Django tests passed
  against PostgreSQL 18.7. `npm run build` and `makemigrations --check --dry-run`
  passed. Confirmed production has no `django_migrations` table, so its schema
  remains untouched. Added the correct test-discovery working directory to the
  README.
- **Problems:** Running `manage.py test` from the repository root discovered no
  tests; running it from `backend` discovers all 3 current tests.
- **Next:** Review and explicitly approve migrating production; then continue
  role and branch APIs.

## 2026-12-06: Neon Postgres setup

- **Done:** Linked Neon project `blue-fire-30620832` to the `production` branch;
  deployed the Postgres policy (no changes were needed); pulled Neon environment
  variables into ignored `.env.local`; configured Django to load that file and
  use transaction-pooling-compatible connection settings. `npm run build`
  passed; Django queried PostgreSQL version 18.7 and the app returned HTTP 200
  from `/admin/login/`.
- **Problems:** `neon init` completed linking/configuration but exited nonzero
  because optional agent-skill installation could not clone its repository due
  to a Git fsmonitor policy error. PostgreSQL migrations have not been run on
  `production`.
- **Next:** Review and explicitly approve applying schema migrations to
  `production`; then continue role and branch APIs.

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
