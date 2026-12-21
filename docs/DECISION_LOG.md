# Decision Log

Status is Proposed or Approved. Only the owner approves.

| Date | Decision | Status |
| --- | --- | --- |
| 2026-12-05 | One developer, about six months to full use | Approved |
| 2026-12-06 | Products shared by all branches, same price unless overridden | Approved |
| 2026-12-06 | Wholesale price depends on quantity | Approved |
| 2026-12-06 | Only owner-authorized people change prices | Approved |
| 2026-12-06 | Sign in with employee number and PIN, issued after HR registration | Approved |
| 2026-12-06 | Wholesale prices apply at a minimum quantity of 25 | Approved |
| 2026-12-06 | Utang is due in one month or four weekly installments; 75% of the previous balance must be paid before any new utang; timely payments increase the PHP 20,000 initial limit by 15% | Approved |
| 2026-12-06 | Increase the utang limit by 15% after each fully repaid on-time loan; compound without a cap | Approved |
| 2026-12-06 | Defer BIR registration and VAT implementation until the store begins operating | Approved |
| 2026-12-06 | Load only the first 50 catalog products; do not load the remaining 250 now | Approved |
| 2026-12-06 | Defer weighing-scale label and delivery confirmations until the store setup is ready | Approved |
| 2026-12-06 | Defer additional checkout business rules until implementation starts | Approved |
| 2026-12-13 | Stock receipts capture supplier, reference, and received unit cost; convert received product units to base stock and keep the cost as a receipt snapshot without changing catalog unit cost | Approved |
| 2026-12-21 | Stock counts snapshot all active products at draft time and are counted in each product's base unit; owners, assigned-branch managers, and assigned-branch stock clerks can draft, edit, and post counts | Approved |
| 2026-12-21 | Posting a stock count requires every product to be counted and is atomic and idempotent; the first count for a product with no prior branch movements records opening stock, and later counts post nonzero variances as stock adjustments | Approved |
| 2026-12-21 | Stock transfers are atomic and idempotent; owners, assigned-branch managers, and assigned-branch stock clerks can transfer base-unit quantities between assigned branches | Approved |
| 2026-12-21 | Expiry dates come from the original date printed by the manufacturer and are preserved through receipts and transfers without recalculation or extension | Approved |
| 2026-12-05 | One modular Django Ninja backend with PostgreSQL on Neon | Proposed |
| 2026-12-05 | Next.js with Tauri for checkout lanes | Proposed |
| 2026-12-05 | Dexie.js offline sales queue | Proposed |
| 2026-12-05 | Use the web app on phones for stock counts first, native Android later | Proposed |
| 2026-12-05 | Record e-wallet payments manually in the first release | Proposed |
