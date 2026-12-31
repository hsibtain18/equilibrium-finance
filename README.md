# USplit

Personal + shared expense OS. Angular web (PWA later) + FastAPI + Postgres.

## Layout

```
usplit/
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

Or start both at once: `scripts/dev.sh` (API on 8000, app on 4200; Ctrl+C stops both).

In another terminal:

```bash
cd frontend && npm install && npm start
```

## Merge bundle on Linux Mint → Android

After copying `usplit-YYYY-MM-DD.zip` to your home machine:

```bash
chmod +x scripts/merge-bundle-and-android.sh
./scripts/merge-bundle-and-android.sh ~/Downloads/usplit-2026-12-08.zip ~/usplit
```

What it does:
1. Merges the zip into `~/usplit` (keeps existing `.env`, skips overwriting `node_modules` / `.venv`)
2. Prints what is **not installed** (Node, JDK, Android SDK/Studio, adb, …) and offers to install it by running `scripts/install-android-tools-linux-mint.sh`
3. Runs `npm install` in `frontend/`, then the backend venv + `alembic upgrade head`
4. Runs Capacitor `cap:sync` (Ionic/Angular native build → `android/`) and optionally `assembleDebug`

The bundle ships **without** `node_modules`, `.venv`, `.git`, `.env`, `ios/` and `android/` to stay small.
An existing `frontend/android/` on your machine is kept; if it is missing the script runs `npx cap add android`.

Useful flags:
```bash
SKIP_ANDROID=1 ./scripts/merge-bundle-and-android.sh ./bundle.zip   # merge + npm only
OPEN_STUDIO=1  ./scripts/merge-bundle-and-android.sh ./bundle.zip   # also open Android Studio
INSTALL_TOOLS=1 ./scripts/merge-bundle-and-android.sh ./bundle.zip  # install missing tools without asking
```

### Install Java, Android Studio and the SDK (Linux Mint 64-bit)

Run after the merge (the merge script calls it for you when tools are missing). Safe to re-run:

```bash
./scripts/install-android-tools-linux-mint.sh --check        # report only
./scripts/install-android-tools-linux-mint.sh                # install everything
./scripts/install-android-tools-linux-mint.sh --no-studio --no-emulator --with-chrome
```

Installs OpenJDK 21, Node 20 + Ionic CLI, Python venv tooling, Android Studio (`~/android-studio`),
the Android SDK (`~/Android/Sdk`: platform-tools, android-35, build-tools 35.0.0, licences accepted),
adb udev rules, optional KVM/emulator, and writes `ANDROID_HOME` / `JAVA_HOME` / `PATH` to `~/.bashrc`.
Opt-ins: `--with-chrome` (for `npm test`), `--with-ollama` (pulls `qwen2.5:1.5b`), `--with-docker`.

LLM model config (after merge): edit `~/usplit/.env` → `LLM_MODEL`, `LLM_BASE_URL`, etc.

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

### Change settings without a redeploy

`/api/v1/admin/config` (header `X-Admin-Key`) adds, updates and deletes settings. Keys whose name contains secret, password, token or api_key are encrypted and never returned. The server reads `google.client_id` and `google.client_secret` today, after the provider row and before the env vars. `GET /api/v1/admin/config/known-keys` lists them.

```bash
curl -X PUT "$API/api/v1/admin/config" -H "X-Admin-Key: $ADMIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"items":[{"key":"google.client_id","value":"..."},{"key":"google.client_secret","value":"..."}]}'
```

Postman: import `postman/usplit-api.postman_collection.json` plus an environment from `postman/`. The collection adds and refreshes the Bearer token itself. Rebuild it with `cd backend && .venv/bin/python scripts/make_postman.py`.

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

3. In Google Cloud Console, add this authorized redirect URI (the browser goes to your API, not the Angular app):
   `http://127.0.0.1:8000/api/v1/auth/social/google/callback`
   and the same path on the deployed API. You can also set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env` and skip the curl; those values stay on the server.
4. Public list (no client id, no secret): `GET /api/v1/auth/social-providers`
5. The Google button sends the browser to `GET /auth/social/google/start`. Google redirects back to the API, which then returns the app to `/auth/social/callback` with a one-time code.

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
- `POST /api/v1/ai/parse` (alias `/ai/parse-expense`) `{ "text": "lunch 850 cash and uber 300" }` → `{ drafts: [...] }`, never saved
  - kinds: `expense`, `income`, `transfer` (own accounts), `iou` (`they_owe` / `i_owe`); expenses may carry `split_with` people (equal split)
  - several items per line (`;`, `,`, newline, `and`, `aur`, `phir`, `then`)
  - Roman Urdu: `aaj`, `kal`, `parson`, `3 din pehle`, `hazar`, `lakh`, `se … mein`, `udhaar`, `dene hain`
  - "Ali paid … split with me and Sara" becomes an IOU for your share
- `POST /api/v1/ai/learn` `{ merchant, category_id?, account_id? }` — merchant memory (the app calls it after each confirmed expense/income); `GET /ai/memory`, `DELETE /ai/memory/{id}`
- `POST /api/v1/ai/ask` `{ "question": "How much did I spend on food last month?" }` — rules (or the LLM, only to pick the intent) map to a fixed query; **every number comes from SQL**. Intents: spend/income totals (by category or merchant), top categories/merchants, balances, who owes me / whom I owe, budget status.
- `GET /api/v1/ai/nudges` — rule-based cards on Home: budget ≥80% or over, spending pace vs last month, bills due in 3 days, IOUs open 14+ days, nothing logged for 3+ days.
- App: **Home → AI text** or `/expenses/ai` → *AI log* tab (edit every draft, Confirm all) or *Ask* tab.

Guardrails: auth required, per-user rate limit on parse/ask, off-topic text rejected (422), no auto-post, sample-data write lock still applies on confirm.

### Accuracy eval

`backend/tests/ai_eval/cases.json` holds 60 labelled sentences (English, Roman Urdu, multi-item, splits, transfers, IOUs, off-topic).

```bash
cd backend
.venv/bin/python -m pytest tests/test_ai_eval.py   # offline parser must stay at 100%
.venv/bin/python scripts/ai_eval.py -v             # live Ollama model (LLM + rule merge)
.venv/bin/python scripts/ai_eval.py --offline -v   # rules only
```

Run the live eval after changing `LLM_MODEL` to compare models.

## Friends, invitations and email

**Add friend** (`/friends/add`): search by the person's **exact email** (no partial matching, rate-limited, so
users cannot be enumerated).

| They are… | What happens |
|---|---|
| On the app | A friend **request** is created. They get an in-app notification + an email and must **accept**. On accept both sides get each other as a friend (`on_app`). Decline is silent; you can't re-send for 7 days. |
| Not on the app | An **invitation email** is sent. When they sign up with that email, the request is waiting for them. |

Email uses plain SMTP. Without `SMTP_HOST` nothing is sent: the invite is marked `not_configured`, the UI says so,
and the invite link is shown so you can share it yourself. Set in `.env`:

```bash
SMTP_HOST=smtp.gmail.com      # empty = email disabled
SMTP_PORT=587
SMTP_USER=you@gmail.com
SMTP_PASSWORD=<app password>
SMTP_FROM="USplit <you@gmail.com>"
SMTP_STARTTLS=true            # or SMTP_USE_SSL=true on port 465
APP_BASE_URL=http://localhost:4200   # used for links inside emails
```

**When someone adds an expense that includes you** (group/trip or a split with friends):
- the expense is recorded in **their** ledger; yours is not changed automatically, and no IOU is created for you
- you get an in-app notification (`shared_expense`) and an email saying who added what and your share
- only group members and mutually-accepted friends are notified; name-only contacts are never emailed
- the person who added it is not notified about their own expense

## Phone notifications

The Android app gets a notification for three things: a friend request, an expense added to a group or trip, and an expense split with you. It needs a free Firebase project:

1. In the [Firebase console](https://console.firebase.google.com) add an Android app with package `com.usplit.app` and download `google-services.json` into `frontend/android/app/`. Build a new APK.
2. Project settings > Service accounts > Generate new private key. Paste the file's contents into `FIREBASE_SERVICE_ACCOUNT_JSON` on Render.

Neither file is committed (both are in `.gitignore`). Without the first, the app skips notifications; without the second, the server sends none. Signing out stops them on every phone of that account. Bill and budget alerts are separate and need no Firebase. Step by step, with testing and troubleshooting: [docs/push-notifications-setup.md](docs/push-notifications-setup.md).

## Privacy policy

The API serves it at `/privacy` (public, no sign-in), and the app links to it from sign-in, sign-up, Settings and the AI Plan screen. The text is in `backend/app/api/privacy_page.py`; change it whenever what is stored or who receives it changes. Its contact address is `privacy@usplit.app`, which must forward to a mailbox you read.

## Languages

The app is in English, Urdu and Arabic, the last two laid out right to left. The English text is the key: wrap new text in `t('…')` or `{{ '…' | t }}` and add it to `frontend/src/app/core/i18n/ur.ts` and `ar.ts`. Sentences the server writes with names or amounts in them go in `server-text.ts`. `npm run check:i18n` fails when a translation is missing. Emails and AI replies are in English.

## Checks on every push

`.github/workflows/tests.yml` runs the backend tests on Postgres, and the translation check, app tests and Android web build. Python packages are pinned in `backend/requirements.txt`; the direct ones are listed in `backend/requirements.in`.

## Deployment (free tiers)

Database stays on Neon. API on Render, app on Cloudflare Pages.

**API (Render).** Push the repo to GitHub, then Render > New > Blueprint > this repo. `render.yaml` sets the build, the
start command (runs `alembic upgrade head`, then one uvicorn worker), a health check on `/health`, and the AI settings.
Fill in the values Render asks for:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Neon string, `postgresql+psycopg://USER:PASSWORD@HOST/DB?sslmode=require` |
| `CORS_ORIGINS` | the app URL, e.g. `https://equilibrium.pages.dev` (comma separated for more) |
| `APP_BASE_URL` | the same app URL (used in links inside emails) |
| `LLM_API_KEY` | your DeepSeek key (leave empty to run without AI) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | optional, for Google sign-in |

`SECRET_KEY` and `ADMIN_API_KEY` are generated by Render. Add the SMTP variables from `.env.example` to send email.

**App (Cloudflare Pages).** Connect the repo with:

- Root directory: `frontend`
- Build command: `npm ci && node scripts/set-api-url.mjs && npm run build`
- Output directory: `dist/frontend/browser`
- Variable: `NG_APP_API_BASE_URL` = your Render URL, e.g. `https://equilibrium-api.onrender.com`

Then put the Pages URL into `CORS_ORIGINS` and `APP_BASE_URL` on Render and redeploy.

Notes:

- The free Render service sleeps after about 15 minutes idle; the first request can take up to a minute. Sign-in waits
  75 seconds and shows a "server is waking up" message. A free uptime ping against `/health` every 10 minutes keeps it warm.
- The login lockout, the AI burst limit and the friend-search limit are held in memory, so run one worker (as the
  blueprint does). The daily AI quota (3 a day) is stored in the database and is correct across restarts and instances.
  Running more than one instance would need a shared store such as Redis for the in-memory limits.
- Rotate any key that was ever pasted into a chat or committed.

## Remote

```text
origin  https://github.com/hsibtain18/equilibrium-finance.git
```

Commit locally anytime. Push when the network allows GitHub (corp may still block). Never commit `.env` or secrets.
