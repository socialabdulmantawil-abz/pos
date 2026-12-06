# Project Status

**Current phase:** Month 1: Foundation (in progress)
**Last updated:** 2026-12-06

## Progress

- Login, logout, PIN change, lockout, expired-lock reset, and CSRF-protected
  session endpoints are implemented.
- Neon Postgres is linked to the `production` branch; Django now loads the
  pooled connection URL from `.env.local`.
- All initial migrations and the available Django tests pass on a temporary,
  schema-only Neon branch. Production remains unmigrated.

## Before coding

- [ ] List about 300 products: barcode, name, unit, cost, retail price, wholesale price
- [ ] Ask an accountant about BIR registration and VAT
- [ ] Decide how invoices are issued before the system is ready
- [ ] Check whether the weighing scale prints barcode labels
- [ ] Define wholesale and utang rules in docs/BUSINESS_RULES.md

## Month 1: foundation

- [x] Repository and environments
- [x] Database schema and migrations (initial migrations validated on SQLite
      and a schema-only Neon branch; production migration remains pending)
- [ ] Logins and roles (authentication flows implemented; role enforcement
      and PIN reset remain)
- [ ] Branches
- [ ] Products, barcodes, units and prices
- [ ] Product import from spreadsheet
- [ ] Exit test: all products are loaded
