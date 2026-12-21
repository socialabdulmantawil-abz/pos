# Business Rules

Confirm tax and legal points with an accountant before launch.

## Tax and BIR

- Not VAT-registered now. Keep VAT as a setting, with exempt goods flagged per product.
- Sales above PHP 3 million a year generally require VAT registration.
- BIR business registration and registered invoices are needed before selling.
- A POS needs BIR registration (Permit to Use and machine ID) before issuing real invoices.
- E-invoicing coverage depends on taxpayer type. Recheck the current rules before launch.

The store is not yet operating, so BIR registration and VAT implementation are
deferred.

## Utang

- The initial customer utang limit is PHP 20,000.
- Before taking a new utang, customers must have repaid at least 75% of the
  aggregate principal across their open loans.
- Payment options are full payment within one month or four weekly installments.
- Full payment is due on the same calendar date in the following month, clamped
  to that month's last day when needed. Weekly installments are due 7, 14, 21,
  and 28 days after the loan is issued.
- After each loan is fully repaid on time, increase the current utang limit by
  15%. The increase compounds and has no cap. Each installment must be paid by
  its due date for the loan to count as on time.
- Reduce the limit by 15% once when a loan first becomes overdue. Do not allow
  another loan until the overdue loan's full remaining balance is repaid.
- Owners and managers may issue utang. Managers must be assigned to the
  issuing branch; repayments may be recorded at any assigned branch in the
  same business.
- No interest or fees are charged.

## Checkout and sales

- Accept cash and manually recorded e-wallet tenders. A sale may split payment
  between one cash tender and one e-wallet tender; require a reference for the
  e-wallet payment. Do not integrate directly with an e-wallet provider.
- Snapshot quoted item prices, gross line totals, discounts, payment tenders,
  and change due on each completed sale.
- Apply discounts only to products explicitly tagged as BNPC 5% or statutory
  20%. Do not add discretionary discounts. Cashiers may apply an eligible
  Senior Citizen or PWD discount; overrides and discretionary discounts are
  not part of this flow. Only owners and managers may configure product
  discount tags.
- Apply the documented BNPC 5% discount to at most PHP 2,500 of eligible
  purchases, with a PHP 125 discount cap per beneficiary per Monday-to-Sunday
  week in Philippine time. Apply the documented 20% statutory discount only
  to products tagged for it. Require the beneficiary type and ID to claim
  either discount. Store a keyed hash of the ID and its last four characters,
  not the full ID.
- A normal online sale is rejected if it would make branch stock negative.
  Offline sales use a signed cached catalog and a unique request ID. Sync may
  make stock negative when multiple lanes sold the same stock; flag those
  sales for manager reconciliation. Block utang and weekly-capped BNPC
  discounts while offline.
- The API provides an internal, non-fiscal receipt reference and receipt data.
  It must say that it is not a BIR tax invoice. BIR/VAT, official invoice
  numbering, and printer integration remain deferred until launch requirements
  are confirmed.

## Inventory

- Track each product's stock separately for each branch, in the product's base
  unit.
- Record opening stock and subsequent adjustments as an auditable movement
  history. Only owners and managers may record these movements; managers must
  be assigned to the branch.
- Record received goods as branch stock receipts. Enter quantities in a
  configured product unit; snapshot its conversion factor and convert stock to
  the product's base unit. Receipts capture supplier name, supplier reference,
  and received unit cost. The received cost is a receipt snapshot and does not
  change the catalog's effective-dated unit cost.
- Stock counts snapshot every active product when the count is drafted and are
  recorded in each product's base unit. Owners, assigned-branch managers, and
  assigned-branch stock clerks can create drafts, enter counted quantities, and
  post counts.
- Posting a count is atomic and requires every product on the count sheet to be
  counted. If a branch product has no prior stock movements, the posted count
  records opening stock; otherwise the difference between counted and on-hand
  stock is posted as an audited adjustment movement. A zero variance does not
  create a movement.
- Convert sold product units to the base unit using the configured unit factor.
- Stock starts at zero until opening stock is recorded. A product's base unit
  cannot be changed after inventory has been initialized.
- Stock transfers are atomic and idempotent. Owners, assigned-branch managers,
  and assigned-branch stock clerks can transfer base-unit quantities from one
  branch to another. A source branch cannot transfer more stock than its
  current batch quantity.
- Expiry dates are recorded from the original date printed by the manufacturer.
  The system preserves that date through receipts and transfers; it does not
  recalculate or extend the date.
- Purchase orders and supplier payments remain deferred.

## Wholesale

- Wholesale pricing applies when the purchased quantity is at least 25 units.

## Senior citizen and PWD

- 5% off basic necessities and prime commodities, up to PHP 125 a week on PHP 2,500 of purchases.
- Record the ID and the weekly use shown in the purchase booklet.
- The separate 20% discount covers other items such as medicines. Set rules per product.
- Registered Barangay Micro Business Enterprises are treated differently for the 5% discount.

Source: [DTI, March 2024](https://dti.gov.ph/news/dti-da-doe-increase-senior-citizens-pwd-special-discounts-basic-goods). Check for newer issuances.

## Privacy

Collect only needed customer data, record consent, and follow the Data Privacy
Act of 2012. Discount IDs are used only to enforce weekly limits; retain a
keyed hash and the last four characters rather than the full ID. Keep
`DISCOUNT_ID_HASH_KEY` stable; changing it prevents new hashes from matching
prior weekly-use records.

## Open questions

- [ ] Expected yearly sales?
- [x] Wholesale price depends on quantity.
- [x] Who can get utang, with what limit and due date?
- [x] What happens when a customer is over the limit or overdue?
- [ ] Does the scale print barcode labels, or do cashiers type the weight?
  Confirm later by testing the physical scale and printer.
- [ ] Will your own riders deliver? Is there a delivery fee?
  Confirm later from the store's planned delivery operating procedure.
- [ ] Who may void sales and process returns?
