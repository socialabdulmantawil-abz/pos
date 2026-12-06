# Project Status

**Current phase:** Month 1: Foundation (in progress)
**Last updated:** 2026-12-06

## Progress

- Owner approved starting Month 1.
- Working on `phase1/foundation-next`; changes must be pushed from this branch, not `main`.
- Login, logout, PIN change, CSRF protection, and lockout API are implemented and covered by tests.

## Before coding

- [ ] List about 300 products: barcode, name, unit, cost, retail price, wholesale price
- [ ] Ask an accountant about BIR registration and VAT
- [ ] Decide how invoices are issued before the system is ready
- [ ] Check whether the weighing scale prints barcode labels
- [ ] Define wholesale and utang rules in docs/BUSINESS_RULES.md

## Month 1: foundation

- [x] Repository and environments
- [ ] Database schema and migrations (initial schema and migrations created; validated on SQLite, not yet validated on PostgreSQL)
- [ ] Logins and roles (login/logout/PIN change and lockout implemented; role enforcement and PIN reset remain)
- [ ] Branches
- [ ] Products, barcodes, units and prices (models and initial migrations created; API remains)
- [ ] Product import from spreadsheet
- [ ] Exit test: all products are loaded
