# Architecture

One modular backend, not microservices.

| Layer | Choice |
| --- | --- |
| Checkout lanes | Next.js packaged with Tauri on desktop PCs |
| Manager web app | Next.js |
| Stock counting and picking | React Native and Expo on Android (see decision log) |
| API | Django and Django Ninja |
| Database | PostgreSQL on Neon |
| Offline queue | Dexie.js on each lane |
| Background jobs | Celery with Redis |
| Hardware | Barcode scanner, scale, cash drawer, ESC/POS printer |

## Offline checkout

1. The lane downloads a signed, branch-scoped catalog containing products,
   effective prices, discount flags, and a stock snapshot.
2. Each completed offline sale gets a UUID request ID and is saved to a local
   outbox with its signed catalog token, sale time, and tenders.
3. Print an internal, non-fiscal receipt locally using the request ID.
4. When online, submit each queued sale to `/api/v1/sales/sync`. The backend
   validates the signed price catalog and makes retries idempotent.
5. If multiple lanes sold the same last stock while offline, accept the
   queued sale, allow the balance to become negative, and flag it for manager
   reconciliation.

The backend exposes the signed-catalog and sale-sync APIs. The Next.js/Tauri
lane application and its Dexie outbox have not been built yet. Offline utang
and weekly-capped BNPC discounts are blocked; other offline discounts use the
product rules in the signed catalog.

## Inventory receiving

The backend records branch stock receipts through
`/api/v1/inventory/receipts`. Owners and assigned-branch managers can submit
idempotent receipts; configured product-unit quantities are converted to base
stock in an atomic transaction. Supplier details and received costs are
snapshotted on the receipt without changing catalog unit-cost history.

## Stock counts

The backend snapshots all active products into a draft stock count through
`/api/v1/inventory/counts`. Owners and assigned-branch managers or stock clerks
can enter counted quantities in each product's base unit and post the complete
count through `/api/v1/inventory/counts/{id}/post`. Posting is atomic and
idempotent. A product's first recorded movement is opening stock; later counts
post nonzero variances as adjustment movements linked to the count line.

## Stock transfers and expiry batches

The backend records branch-to-branch transfers through
`/api/v1/inventory/transfers`. Owners, assigned-branch managers, and
assigned-branch stock clerks can submit idempotent transfers. A transfer
atomically debits the source branch and credits the destination branch in base
units, creates paired movement history, and rejects insufficient batch stock.

Receipt and transfer lines can carry the original manufacturer expiration date.
The system keeps separate branch/product batches by expiration date and
preserves the date through transfer. It does not recalculate or extend the
manufacturer date.

## Limits to design for

- A signed catalog remains usable offline until the device refreshes it. A
  Django signing-key rotation can invalidate queued catalogs and prevent their
  sales from syncing. Rotate the key only after lane outboxes are empty.
- The internal receipt reference is the sale UUID and is not BIR invoice
  numbering. Confirm official receipt requirements with an accountant before
  launch.
