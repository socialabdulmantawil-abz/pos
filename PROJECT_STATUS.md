# Project Status

**Current phase:** Month 1: Foundation (in progress)
**Last updated:** 2026-12-06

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
  repayment requirement, a PHP 20,000 initial limit, and 15% limit increases
  for on-time payment.
- BIR/VAT work is deferred until the store begins operating.
- The remaining 250 source products will not be loaded for now.
- Weighing-scale labels, delivery rules, and additional checkout rules are
  deferred until implementation is ready.
- Neon Postgres is linked to the `production` branch; Django now loads the
  pooled connection URL from `.env.local`.
- All initial migrations are applied to Neon production and verified through
  Django's pooled connection. The production database currently has no app
  users or product records.

## Before coding

- [ ] List about 300 products: barcode, name, unit, cost, retail price, wholesale price
- [ ] Ask an accountant about BIR registration and VAT
- [ ] Decide how invoices are issued before the system is ready
- [ ] Check whether the weighing scale prints barcode labels
- [ ] Define wholesale and utang rules in docs/BUSINESS_RULES.md

## Month 1: foundation

- [x] Repository and environments
- [x] Database schema and migrations (validated on SQLite and a schema-only
      Neon branch, then applied to Neon production)
- [x] Logins and roles (authentication, lockout, PIN flows, and role enforcement)
- [x] Branches
- [x] Employee APIs
- [ ] Products, barcodes, units and prices (catalog APIs implemented; owner
      approval/pull request synchronization pending)
- [ ] Product import from spreadsheet (import APIs implemented; real products
      remain to be supplied and loaded)
- [ ] Exit test: all products are loaded (first 50 of the 300 loaded and
      spot-checked; remaining 250 pending)
