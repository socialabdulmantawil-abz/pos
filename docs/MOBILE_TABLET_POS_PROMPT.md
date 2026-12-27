# Mobile and Tablet POS Implementation Prompt

Use this prompt when implementation of the cashier and customer-facing mobile/tablet POS begins.

## Prompt

Build the POS module of my existing grocery store system in the Philippines.

### Before coding

- Inspect the repository. Reuse its structure, models, authentication, API style, and UI components. Do not rebuild or delete what already works.
- Report what exists, what is missing, and your phased plan, then wait for my approval.

### Stack

Use React Native + TypeScript with Expo Go for the tablet POS. Keep the existing Next.js manager app and the existing Django + Django Ninja backend with Neon Postgres. Tauri remains a separate desktop option. Flag any conflict with the repository and the tablet runtime. Target devices are two tablets per lane.

Dexie.js is listed as an earlier offline preference, but it depends on IndexedDB and is not a drop-in storage layer for React Native. Choose a compatible offline queue before implementing offline sales. Confirm Expo Go support before choosing direct ESC/POS printer integration.

### Business

- Main branch plus two branches, two lanes and ten staff per branch, and about 300 products.
- Currency is PHP. The business is not VAT-registered. Do not calculate VAT or show VAT lines. Keep tax settings configurable.
- Products are shared by all branches with one price unless a branch overrides it.
- Sell by piece and by weight, with 0.25 kg steps in the UI.
- Wholesale price applies by quantity tier.
- Utang (store credit) and delivery are required.
- Staff sign in with employee number and PIN. HR registers an employee before a PIN is issued.
- Only people authorized by the owner may change prices.

### Cashier screen (landscape tablet)

- Arrange the screen from top to bottom with category buttons, search/barcode box, item list, total, item count, status and Pay, action panel, then a full-width "Actions" bar.
- Use main color `#1f5c46`, manager color `#7a4a00`, and touch targets at least 44 px.
- Tapping a category opens a bottom sheet covering the lower 50% with its products. Keep it open until "Done" is tapped.
- Search shows only the two closest matches and allows small typos. Enter adds an exact barcode match, or the first match for text search.
- Put the newest punched item at the top and highlight it, including when the item was already in the cart. The + button must not reorder rows.
- Show the - and remove buttons only in manager mode.

### Actions

- "Actions" opens or closes the panel. It is closed by default.
- Cashier actions are Hold sale, Recall sale (empty cart only), Price check, Reprint receipt, Sync data, and Manager.
- Entering Manager asks for a manager PIN, checked on the server, with limited attempts. Hide categories, search, and cashier actions. The Actions bar reads "Lock Manager Mode".
- Manager actions are Void item, Void sale, Return, Refund, Discount, Senior / PWD, Price override, Open drawer, Cash in / out, X reading, and Z reading.
- Tap an item to select it before Void item.
- Price override requires the owner-granted price permission, not just the manager role.
- With an empty cart, disable Pay and hide Hold sale, Void item, Void sale, Discount, Senior / PWD, and Price override.

### Payment

- Cash accepts amount received and calculates change.
- Utang requires a selected customer and records the balance.
- Delivery flags the sale and captures customer and address.

### Customer tablet

- Read-only display of item, quantity, price, and total. Show the newest item at the top.
- Pair it to one register and update it live over WebSocket (Django Channels). Reload the cart on reconnect.

### Rules

- The server calculates and validates prices and totals. Store money as decimals, never floats.
- Log who performed every void, return, refund, discount, override, and drawer opening.
- Sales must work offline and sync once, with no duplicates. State which actions need a connection, and explain how customer display and manager PIN behave offline.
- Test every rule above, per branch and per register.

### Visual references

Use the attached images as visual guidance for layout, spacing, and color:

- `Cashier tablet (Scan-first) cashier pos.png` for the cashier view.
- `Cashier tablet (Scan-first) manager pos.png` for the manager action panel and manager-mode treatment.
- `Customer tablet.png` for the read-only customer display.

The source images were provided from `C:\Users\socia\OneDrive\Desktop\POS Register Screen-png`. Treat their depicted controls as visual references. The written requirements above define behavior and scope.
