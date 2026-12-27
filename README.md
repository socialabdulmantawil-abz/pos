# Grocery Store SaaS

A system for a Philippine grocery with one main branch and two other branches. It is built by one developer, with full use targeted around June 2027.

## Month 1 setup

```powershell
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r backend/requirements.txt
Copy-Item .env.example .env
docker compose up -d postgres
python backend/manage.py migrate
python backend/manage.py runserver
```

The Neon CLI can link this project to a Neon Postgres branch and write its
connection variables to `.env.local`. Django loads `.env.local` before `.env`,
so the Neon `DATABASE_URL` is used when both files exist. The app uses Neon's
pooled connection URL for normal requests; use a direct connection when
applying migrations. Run `npm run build` from an activated project virtual
environment to run Django's system checks.

## Running tests

Run Django test discovery from the backend directory so it finds each
installed app's `tests.py`:

```powershell
Push-Location backend
python manage.py test
Pop-Location
```

## Where files go

| File | Location | Purpose |
| --- | --- | --- |
| README.md | repo root | Overview |
| AGENT.md | repo root | Instructions for the AI coding agent |
| DEVELOPMENT_RULES.md | repo root | Coding and review rules |
| PROJECT_STATUS.md | repo root | Current phase and checklist |
| AI_SESSION_HANDOFF.md | repo root | Notes between coding sessions |
| PRODUCT_REQUIREMENTS.md | docs/ | What the system must do |
| ARCHITECTURE.md | docs/ | Stack and offline design |
| DATABASE.md | docs/ | Tables and data rules |
| BUSINESS_RULES.md | docs/ | Pricing, discounts, utang, compliance |
| ROADMAP.md | docs/ | Six-month plan |
| DECISION_LOG.md | docs/ | Decisions and their status |
| MOBILE_TABLET_POS_PROMPT.md | docs/ | Approved-workflow prompt and visual references for the cashier and customer tablet POS |
| mobile-pos/ | repo root | React Native + Expo Go tablet cashier app |
| web-app/ | repo root | Next.js web workspace for store owners and staff |

## Tablet POS with Expo Go

```powershell
Set-Location mobile-pos
Copy-Item .env.example .env
# Set EXPO_PUBLIC_API_BASE_URL in .env to the Django server's LAN address.
npm install
npm start
```

Open Expo Go on an Android tablet and scan the development QR code. The tablet
and development computer must be able to reach each other on the network.
