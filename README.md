# Equilibrium Finance

Personal + shared expense OS. Angular web (PWA later) + FastAPI + Postgres.

## Layout

```
equilibrium-finance/
├── frontend/          # Angular app
├── backend/           # FastAPI API
├── db/                # Postgres init, migrations, seeds
├── docker-compose.yml # Local Postgres
└── .env.example       # Copy to .env (never commit .env)
```

## Quick start (local)

```bash
cp .env.example .env
docker compose up -d
cd backend && python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

In another terminal:

```bash
cd frontend && npm install && npm start
```

## Ionic + Capacitor (native)

The Angular app is wrapped with Ionic (`ion-app`, Ionic tab bar/FAB) and Capacitor 7 for iOS/Android.

```bash
cd frontend
npm install
npm run cap:sync          # build native config + sync web assets
npm run cap:android       # open Android Studio
npm run cap:ios           # open Xcode (macOS)
```

- Dev API from Android emulator uses `http://10.0.2.2:8000/api/v1` (`environment.native.ts`).
- Optional LAN override (allowlisted prefixes only): `localStorage.setItem('eq_api_base_url', 'http://192.168.x.x:8000/api/v1')`.
- Keep the FastAPI server running and allow LAN/cleartext for local native testing.
- Production builds use `environment.prod.ts` (HTTPS API) and do not prefill demo credentials.
- Set a strong `SECRET_KEY` whenever `APP_ENV` is not `development`/`test` — the API refuses weak defaults.
- Native plugins wired: StatusBar, SplashScreen, Keyboard, App back-button, Network → offline sync.
- Android project is ready (`frontend/android`). iOS project is scaffolded (`frontend/ios`); run `pod install` inside `frontend/ios/App` after selecting full Xcode (`xcode-select -s /Applications/Xcode.app`).

## Security baseline

- Secrets only in `.env` / host env vars
- Short-lived access tokens + refresh rotation (API)
- Ownership checks on every money resource
- Audit log for financial writes

## Social login

Buttons on login/register are driven by enabled rows from the API (not hard-coded).

1. Set `ADMIN_API_KEY` in `.env`
2. Add a provider (Google example — paste client id/secret from Google Cloud / your attendance app):

```bash
curl -X POST http://127.0.0.1:8000/api/v1/auth/social-providers \
  -H "Content-Type: application/json" \
  -H "X-Admin-Key: $ADMIN_API_KEY" \
  -d '{
    "provider_key": "google",
    "display_name": "Google",
    "client_id": "YOUR_GOOGLE_CLIENT_ID",
    "client_secret": "YOUR_GOOGLE_CLIENT_SECRET",
    "icon": "google",
    "enabled": true,
    "sort_order": 1
  }'
```

3. In Google Cloud Console for that OAuth client, add authorized JavaScript origin:
   `http://localhost:4200` (and your production web origin later).
4. Public list (no secrets): `GET /api/v1/auth/social-providers`
5. App buttons appear automatically; Google uses Identity Services → `POST /auth/social/login`

Disable with `PATCH /api/v1/auth/social-providers/google` and `{ "enabled": false }`.

## AI text → transaction (feasibility)

**Verdict: feasible as a thin v1**, not a full AI product yet.

Recommended shape later:
1. Client sends a short free-text line (`"Nayatel 3500 yesterday"` / `"Careem lunch 850 split with Ali"`).
2. Backend calls a small LLM (or a constrained parser) with a **JSON schema** matching `TransactionCreate` / expense+split fields (amount, date, merchant, account hint, category hint, optional people).
3. API returns a **draft proposal** the user confirms; only then call the existing create-expense / split endpoints.
4. Guardrails: no auto-post without confirm, hard amount/date validation, sample-data write lock still applies, keep prompts + logs out of PII-heavy paths, rate-limit the parse endpoint.

Not needed for v1 locked gaps: streaming chat UI, receipt OCR, multi-turn agent, or embedding search. Ionic / Capacitor and real web-push stay after local offline queue.

## Remote

```text
origin  https://github.com/hsibtain18/equilibrium-finance.git
```

Commit locally anytime. Push when the network allows GitHub (corp may still block). Never commit `.env` or secrets.
