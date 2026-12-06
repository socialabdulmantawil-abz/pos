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

1. The lane keeps a local copy of products, prices and discount rules.
2. Each sale gets a unique ID on the lane and is saved locally first.
3. The receipt prints without waiting for the server.
4. Queued sales upload when the internet returns.
5. The server ignores an ID it has already accepted.

## Limits to design for

- Two lanes can sell the same last item while offline. Allow negative stock and flag it.
- Credit limits and weekly senior or PWD caps cannot be checked across lanes while offline. Decide the offline rule before building.
- Receipt numbering must stay unique per machine. Confirm the format with BIR requirements.
