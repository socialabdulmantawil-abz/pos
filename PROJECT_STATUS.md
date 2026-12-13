# Project Status

**Current phase:** Month 3: Receiving (stock receipt API implemented locally)
**Last updated:** 2026-12-13

## Progress

- Login, logout, PIN change, lockout, expired-lock reset, and CSRF-protected
  session endpoints are implemented.
- Owner/HR employee management, PIN reset, branch assignment, role
  enforcement, and branch access are implemented and tested.
- Branches are scoped to the signed-in business; only the owner can manage them.
- Categories, products, units, barcodes, and price history APIs are implemented
  with business isolation and Month 1 role/price permissions.
- Owner-authorized price changes and owner-only price-permission grants are
  implemented and tested.
- Owner-only CSV import preview and all-or-nothing commit APIs are implemented
  and tested, with [products_template.csv](products_template.csv) as the upload format.
- Neon production has a first setup business and owner, plus the first 50
  grocery products from [philippine_grocery_top_300_products.csv](philippine_grocery_top_300_products.csv).
  A 30-product spot check passed against names, barcodes, costs, retail prices,
  and wholesale prices.
- Wholesale minimum quantity is confirmed as 25.
- Utang will use one-month or four-weekly-installment terms, a 75% prior-balance
  repayment requirement, a PHP 20,000 initial limit, and a compounding 15%
  increase after each fully repaid on-time loan, without a cap.
- Customer credit records, loan schedules, payment allocation, cross-branch
  repayments, idempotent API requests, and one-time 15% overdue reductions are
  merged in PR #10. The credit migration was applied to Neon production on
  2026-12-06 after explicit approval.
- Cash-only sale recording with line-item price snapshots and cash-change
  calculation is merged in PR #11.
- Branch-level inventory and atomic stock deduction during sales were merged
  in PR #12. Stock starts at zero and sales that exceed available stock are
  rejected. The inventory migrations were applied to Neon production on
  2026-12-06 after explicit approval.
- The stock-receiving API records supplier/reference and received unit-cost
  snapshots, converts configured product units to base stock, and atomically
  updates branch balances and movement history. Owners and assigned-branch
  managers can create idempotent receipts. Receipt costs do not update catalog
  unit costs; lot/expiry tracking remains deferred. The new migration has not
  been applied to Neon.
- BIR/VAT work is deferred until the store begins operating.
- The remaining 250 source products will not be loaded for now.
- Weighing-scale labels, delivery rules, and additional checkout rules are
  deferred until implementation is ready.
- Neon Postgres is linked to the `production` branch; Django now loads the
  pooled connection URL from `.env.local`.
- All initial migrations are applied to Neon production and verified through
  Django's pooled connection.
- Checkout price quotes use branch price overrides, effective dates, decimal
  quantities, and the confirmed wholesale minimum. Utang policy helpers capture
  the confirmed repayment and limit-growth calculations.
- In progress on `phase2/payment-discounts-offline`: backend support for split
  cash/e-wallet tenders, tagged Senior Citizen/PWD discounts, internal
  non-fiscal receipt data, signed offline catalogs, idempotent sale sync, and
  oversell review flags. All 87 Django tests, `npm run build`,
  `makemigrations --check --dry-run`, and `git diff --check` pass locally.
  All Django migrations were tested on the Neon migration-test branch and
  applied to production on 2026-12-06; existing business, branch, owner, 50
  products, and 50 barcodes were verified afterward. Commit `1d53d13` is
  pushed; PR creation is blocked because the active GitHub token cannot create
  pull requests. The lane UI, Dexie outbox, and printer integration remain
  unbuilt.
- All 91 Django tests pass against in-memory SQLite; the inventory-specific
  suite has 11 tests. Django checks and `makemigrations --check --dry-run`
  pass. Production was inspected read-only: the catalog tables have 50
  products, units, and unit costs, 50 barcodes, and 100 prices; inventory,
  customers, and sales remain empty.

## Before coding

- [x] Select initial catalog size (first 50 products; remainder deferred)
- [ ] Ask an accountant about BIR registration and VAT (deferred until operations)
- [ ] Decide how invoices are issued before the system is ready (deferred)
- [ ] Check whether the weighing scale prints barcode labels (deferred)
- [x] Define initial wholesale and utang rules in docs/BUSINESS_RULES.md

## Month 1: foundation

- [x] Repository and environments
- [x] Database schema and migrations (validated on SQLite and a schema-only
      Neon branch, then applied to Neon production)
- [x] Logins and roles (authentication, lockout, PIN flows, and role enforcement)
- [x] Branches
- [x] Employee APIs
- [x] Products, barcodes, units and prices
- [x] Product import from spreadsheet
- [x] Exit test for the approved initial catalog (50 loaded, 30 spot-checked;
      the remaining 250 are intentionally deferred)

## Month 2: checkout and sales

- [x] Price quote API using branch pricing and the confirmed quantity-25
      wholesale threshold
- [x] Customer credit ledger and repayment workflows implemented and merged
- [x] Cash-only sales persistence implemented and merged
- [x] Branch-level inventory ledger and sale deductions implemented,
      validated, and merged in PR #12
- [ ] Payment methods, discounts, receipts, and offline sync (owner decisions
      confirmed; backend implementation and validation in progress)

## Month 3: inventory operations

- [x] Branch stock-receiving backend API with atomic quantity conversion,
      supplier/reference and cost snapshots, and idempotent requests
- [ ] Apply the receiving migration to Neon only after explicit approval
- [ ] Add stock transfers, counts, and expiry tracking
