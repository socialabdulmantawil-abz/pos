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

- The initial completed-sale flow accepts cash only. Save the quoted item
  details and the cash received; calculate any change due.
- A completed sale deducts inventory at the same time. Reject the entire sale
  if any item would take branch stock below zero.
- Do not apply discounts or taxes in this first sales flow. BIR/VAT, other
  payment methods, split tenders, receipts, and offline sync remain deferred.

## Inventory

- Track each product's stock separately for each branch, in the product's base
  unit.
- Record opening stock and subsequent adjustments as an auditable movement
  history. Only owners and managers may record these movements; managers must
  be assigned to the branch.
- Convert sold product units to the base unit using the configured unit factor.
- Stock starts at zero until opening stock is recorded. A product's base unit
  cannot be changed after inventory has been initialized.

## Wholesale

- Wholesale pricing applies when the purchased quantity is at least 25 units.

## Senior citizen and PWD

- 5% off basic necessities and prime commodities, up to PHP 125 a week on PHP 2,500 of purchases.
- Record the ID and the weekly use shown in the purchase booklet.
- The separate 20% discount covers other items such as medicines. Set rules per product.
- Registered Barangay Micro Business Enterprises are treated differently for the 5% discount.

Source: [DTI, March 2024](https://dti.gov.ph/news/dti-da-doe-increase-senior-citizens-pwd-special-discounts-basic-goods). Check for newer issuances.

## Privacy

Collect only needed customer data, record consent, and follow the Data Privacy Act of 2012.

## Open questions

- [ ] Expected yearly sales?
- [x] Wholesale price depends on quantity.
- [x] Who can get utang, with what limit and due date?
- [x] What happens when a customer is over the limit or overdue?
- [ ] Does the scale print barcode labels, or do cashiers type the weight?
  Confirm later by testing the physical scale and printer.
- [ ] Will your own riders deliver? Is there a delivery fee?
  Confirm later from the store's planned delivery operating procedure.
- [ ] Who may give discounts, void sales and process returns?
