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

## Merge bundle on Linux Mint → Android

After copying `equilibrium-finance-YYYY-MM-DD.zip` to your home machine:

```bash
chmod +x scripts/merge-bundle-and-android.sh
./scripts/merge-bundle-and-android.sh ~/Downloads/equilibrium-finance-2026-12-08.zip ~/equilibrium-finance
```

What it does:
1. Merges the zip into `~/equilibrium-finance` (keeps existing `.env`, skips overwriting `node_modules` / `.venv`)
2. Prints what is **not installed** (Node, JDK, Android SDK/Studio, adb, …) with install hints
3. Runs `npm install` in `frontend/`
4. Runs Capacitor `cap:sync` (Ionic/Angular native build → `android/`) and optionally `assembleDebug`

Useful flags:
```bash
SKIP_ANDROID=1 ./scripts/merge-bundle-and-android.sh ./bundle.zip   # merge + npm only
OPEN_STUDIO=1  ./scripts/merge-bundle-and-android.sh ./bundle.zip   # also open Android Studio
```

LLM model config (after merge): edit `~/equilibrium-finance/.env` → `LLM_MODEL`, `LLM_BASE_URL`, etc.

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

## AI text → transaction (local / offline)

Thin **parse → confirm → create** flow. FastAPI calls a **local Ollama** model on the same host; if Ollama is down, a deterministic heuristic parser still returns a draft. Nothing is posted until the user confirms in the app.

### Setup (home E2E)

```bash
# Install + pull a small instruct model (once)
ollama serve   # if not already running
ollama pull qwen2.5:1.5b   # lightest default that still handles expense → JSON

# API env (see .env.example)
LLM_ENABLED=true
LLM_BASE_URL=http://127.0.0.1:11434
LLM_MODEL=qwen2.5:1.5b
LLM_FALLBACK_HEURISTIC=true
```

### Endpoints / UI

- `GET /api/v1/ai/status` — LLM reachability + config
- `POST /api/v1/ai/parse-expense` `{ "text": "Nayatel 3500 yesterday" }` → draft only
- App: **Home → AI text** or `/expenses/ai` → edit draft → Confirm & save (existing create transaction)

Guardrails: auth required, per-user rate limit, no auto-post, sample-data write lock still applies on confirm.

## Remote

```text
origin  https://github.com/hsibtain18/equilibrium-finance.git
```

Commit locally anytime. Push when the network allows GitHub (corp may still block). Never commit `.env` or secrets.
