# Development Rules

## Data

- Store money and quantities as decimals, never floating point.
- Every table has business_id. Operational tables also have branch_id.
- Stock changes only through stock_movement records.
- Utang balances change only through credit_ledger records.
- Completed sales are never edited or deleted. Use returns or voids with a reason.
- Records created offline use IDs generated on the device.

## Code

- One Django app per module.
- TypeScript strict mode in all frontends.
- Business rules are calculated and verified in the backend. Offline checkout uses the same tested rules.
- No secrets in the repository.

## Testing

- Required tests: totals, discounts, weighed items, wholesale prices, stock movements, credit limits and offline sync.
- A retried sync must never create a duplicate sale.
- A user from one business must never read another business's data.

## Review

- Small commits, one purpose each.
- Database migrations are reviewed before they run on real data.
- Back up before any production migration and test that restores work.

## Git workflow

- Start every change from an up-to-date `main` and make it on a new working branch. Do not edit or commit directly on `main`.
- Commit and push each successful, coherent edit to the working branch before beginning another change.
- Fetch and verify the local branch matches its GitHub remote after every push.
- Never force-push, overwrite remote changes, or include secrets, local environments, or generated databases in a commit.
