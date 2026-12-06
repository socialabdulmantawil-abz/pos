# Database

This is a starting outline. Columns are finalized in the Month 1 schema design.

| Area | Tables |
| --- | --- |
| Organization | business, branch, user, role, device |
| Products | product, barcode, unit_conversion, price, promo |
| Sales | sale, sale_line, payment, return, invoice, shift, discount_record |
| Stock | product_batch, stock_movement, count, transfer, damage |
| Purchasing | supplier, purchase_order, goods_receipt, supplier_payment |
| People | employee, roster, attendance, leave, payroll_run |
| Money | account, journal_entry, expense, cash_close |
| Customers | customer, consent, loyalty_ledger, credit_ledger, feedback, delivery |

Build only the tables the current phase needs.

## Rules

- business_id on every table, branch_id on operational tables.
- Stock on hand is the sum of stock movements.
- Sale lines keep the price and cost at the time of sale.
- Weighed quantities allow three decimal places.
- Issued invoices are corrected with new documents, never edited.
