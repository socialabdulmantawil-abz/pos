# Month 1 Spec: Foundation

**Status:** Draft, awaiting owner approval

## 1. Scope

**In:** logins, roles, branches, units, products, barcodes, prices, spreadsheet import.

**Out:** checkout, stock quantities, utang, delivery, offline sync, device registration.

**Exit test:** all products in the owner-approved initial catalog are loaded
and checked against its source list. The owner selected the first 50 products
from the 300-product candidate list for the initial catalog; the remaining 250
are deferred.

## 2. Confirmed rules

- Products are shared by all branches.
- Prices are the same everywhere unless a branch overrides them.
- Wholesale price depends on quantity.
- Wholesale pricing starts at quantity 25.
- Only people the owner authorizes can change prices.
- HR registers an employee before a PIN is issued.
- Users sign in with employee number and PIN.

**Assumed:** each user belongs to one business.

## Sign-in rules

- The PIN is 6 random digits, never derived from the employee number.
- HR sees a new PIN once. Only its hash is stored.
- The employee changes the PIN at first sign-in.
- Five wrong tries lock the account for 15 minutes.
- HR or the owner can reset a PIN or deactivate an employee, which ends their sessions.
- HR cannot reset the owner's PIN.
- The first owner account is created during server setup.

## 3. Database

All tables have `id` (UUID), `created_at` and `updated_at`. All except `business` have `business_id`.

| Table | Columns | Constraints |
| --- | --- | --- |
| business | code, name, vat_registered (default false) | code unique |
| branch | code, name, address, is_main, is_active | code unique per business; one main branch |
| user | employee_number, pin_hash, full_name, role, can_change_prices (default false), must_change_pin, failed_attempts, locked_until, is_active | employee_number unique per business |
| user_branch | user_id, branch_id | pair unique |
| category | name | name unique per business |
| product | sku, name, name_fil, category_id, base_unit (pc or kg), sold_by_weight, vat_status, discount_type, is_active | sku unique per business |
| product_unit | product_id, name, factor, is_base | name unique per product; factor above 0; one base unit with factor 1 |
| barcode | product_unit_id, code (text) | code unique per business |
| price | product_unit_id, branch_id (empty means all), tier (retail or wholesale), min_qty, amount, effective_from, created_by | amount and min_qty above 0; no duplicate for same unit, branch, tier, min_qty and start |
| unit_cost | product_id, amount per base unit, effective_from, created_by | amount 0 or more |
| audit_log | user_id, action, table_name, record_id, changes (JSON) | append only |

**Values**

- role: owner, hr, manager, cashier, stock_clerk
- vat_status: vatable, exempt (stored now, not applied while non-VAT)
- discount_type: none, bnpc_5, statutory_20

**Data rules**

- Money: decimal(12,2). Unit cost: decimal(12,4). Quantity and factor: decimal(12,3).
- A price change adds a new row. Old rows are never edited.
- A branch price overrides the all-branch price.
- Products are deactivated, not deleted.
- Weighed products use base unit kg.
- Related records must belong to the same business.
- Set up the custom Django user model before the first migration.

## 4. Permissions

| Action | Owner | HR | Manager | Cashier | Stock clerk |
| --- | --- | --- | --- | --- | --- |
| Manage branches | Yes | No | No | No | No |
| Register employees, reset PINs | Yes | Yes, except owner | No | No | No |
| Authorize price changes | Yes | No | No | No | No |
| Edit products and barcodes | Yes | No | Yes | No | Yes |
| Change prices | Yes | If authorized | If authorized | If authorized | If authorized |
| View cost | Yes | No | Yes | No | No |
| View products and prices | Yes | Yes | Yes | Yes | Yes |
| Import products | Yes | No | No | No | No |

HR cannot create owner accounts or change their own role.

The backend enforces these, including hiding cost from API responses.

## 5. API

Base path `/api/v1`. All endpoints except login need authentication. `business_id` comes from the signed-in user, never from the request.

| Method and path | Purpose |
| --- | --- |
| POST /auth/login, POST /auth/logout | Sign in (business code, employee number, PIN) and out |
| POST /auth/change-pin | Change own PIN |
| POST /users/{id}/reset-pin | Issue a new PIN |
| PATCH /users/{id}/price-permission | Owner grants or removes price changes |
| GET /auth/me | Current user, role and branches |
| GET, POST /branches; PATCH /branches/{id} | Branches |
| GET, POST /users; PATCH /users/{id} | Employee registration and branch assignment |
| GET, POST /categories | Categories |
| GET, POST /products | List with search and paging; create |
| GET, PATCH /products/{id} | Detail and edit |
| POST /products/{id}/units | Add a unit |
| POST /units/{id}/barcodes | Add a barcode |
| POST /units/{id}/prices | Add a new price |
| GET /barcodes/{code} | Find product and unit by scan |
| POST /imports/products/preview | Validate a file without saving |
| POST /imports/products/commit | Save a validated file |

Errors: 400 invalid input, 401 not signed in, 403 not allowed, 404 not found, 409 duplicate.

## 6. Screens

1. Login and change PIN
2. Branches
3. Employees: register, reset PIN, authorize price changes
4. Product list with search by name, SKU or barcode
5. Product form with units, barcodes, prices and cost
6. Import: upload, preview errors, confirm

## 7. Spreadsheet import

Use `products_template.csv`, one row per product.

- Required: sku, name, category, base_unit, retail_price
- Optional: name_fil, barcode, cost, wholesale fields, case fields, discount_type, vat_status
- Defaults: discount_type none, vat_status vatable
- base_unit `kg` marks the product as sold by weight
- Wholesale price and minimum quantity go together
- Case name, factor and retail price go together
- Import barcodes as text so leading zeros survive
- Any error blocks the whole file, with row numbers shown
- An existing SKU is reported as an error, not overwritten

## 8. Build order

1. Repository, environments, database
2. Business, branch, user and permissions
3. Product tables and API
4. Screens
5. Import
6. Load real products and verify

## 9. Done when

- [ ] Each role can do only what the table allows
- [ ] An unauthorized user cannot change a price, including through the API
- [ ] Lockout, first-sign-in PIN change and PIN reset work
- [ ] A user cannot read another business's data
- [ ] Duplicate SKU and barcode are rejected
- [ ] Price history is kept
- [ ] Scanning a case barcode returns the case unit and price
- [ ] Bad import files save nothing
- [ ] Product count matches the source list
- [ ] Spot check of 30 products matches names, barcodes and prices
