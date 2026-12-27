# Project Status

**Current phase:** Month 3: Inventory operations (stock counts implemented and
migration applied)
**Last updated:** 2026-12-27

## Mobile/tablet POS prompt

- [x] Added the cashier and customer tablet POS implementation prompt in
  [docs/MOBILE_TABLET_POS_PROMPT.md](docs/MOBILE_TABLET_POS_PROMPT.md). It
  includes the supplied screen images as visual references. Implementation
  has started in `mobile-pos/`. Its cashier shell passes Expo lint, TypeScript,
  and Android bundle export. It has not been tested on a tablet.

## Progress

- Employee 201 file management is implemented locally: onboarding drafts,
  profile validation, HR/owner-only access, optional private documents,
  redacted audit metadata, profile completion, separate POS access controls,
  and employee profile/edit views. Migration `accounts.0003` is applied to the
  configured Neon database.
- Product catalog CRUD screens are implemented locally with guided add/edit,
  product details, duplicate, and deactivate/reactivate flows. Product core
  data, units, barcode, and effective-dated price/cost records save atomically
  through the catalog API.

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
  unit costs; lot/expiry tracking remains deferred. The API was merged in PR
  #15, and migration `inventory.0003_stockreceipt_stockreceiptline_and_more`
  was tested on a disposable Neon branch and applied to production after
  explicit approval. Production has both receipt tables and zero receipts.
- Stock count drafts snapshot all active products; owners and assigned-branch
  managers or stock clerks can enter counted base-unit quantities, then post a
  complete, atomic, idempotent count. The first count for a branch product with
  no prior movements records opening stock; later counts post nonzero variances
  as adjustment movements linked to the count sheet. The API was merged in PR
  #17, and migration `inventory.0004_stock_counts` was tested on a disposable
  production-derived branch and applied to Neon production after explicit
  approval. Production retains 50 products and has zero stock-count records.
- BIR/VAT work is deferred until the store begins operating.
- The remaining 250 source products will not be loaded for now.
- Weighing-scale labels, delivery rules, and additional checkout rules are
  deferred until implementation is ready.
- Neon Postgres is linked to the `production` branch; Django now loads the
  pooled connection URL from `.env.local`.
- All Django migrations, including stock receipts, are applied to Neon
  production and verified through a direct connection.
- Checkout price quotes use branch price overrides, effective dates, decimal
  quantities, and the confirmed wholesale minimum. Utang policy helpers capture
  the confirmed repayment and limit-growth calculations.
- Backend support for split cash/e-wallet tenders, tagged Senior Citizen/PWD
  discounts, internal non-fiscal receipt data, signed offline catalogs,
  idempotent sale sync, and oversell review flags is merged in PRs #14 and #15.
  A local Expo cashier UI exists in `mobile-pos/`; offline queue, printer
  integration, customer display, manager mode, and device validation remain
  outstanding.
- Named cash, GCash, Maya, and card payment methods are implemented locally in
  the sales API and model. The backend suite passes with these changes. The
  `sales.0004_payment_methods` migration is committed locally but has not been
  applied to Neon.
- All 96 Django tests pass against in-memory SQLite; the inventory-specific
  suite has 16 tests. Django checks and `makemigrations --check --dry-run`
  pass. Production has 50 products, units, and unit costs, 50 barcodes, and
  100 prices. After the receiving migration, the receipt tables exist and
  contain no receipts; prior inspection found no inventory balances or
  movements, customers, or sales.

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
- [x] Payment methods, discounts, receipts, and offline sync backend
      implementation and validation (merged in PRs #14 and #15)

## Month 3: inventory operations

- [x] Branch stock-receiving backend API with atomic quantity conversion,
      supplier/reference and cost snapshots, and idempotent requests
- [x] Apply the receiving migration to Neon after explicit approval
- [x] Stock count drafts, base-unit entry, and atomic opening/variance posting
      (merged in PR #17; migration applied to Neon after explicit approval)
- [ ] Add stock transfers and expiry tracking
