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

## Remote

```text
origin  https://github.com/hsibtain18/equilibrium-finance.git
```

Commit locally anytime. Push when the network allows GitHub (corp may still block). Never commit `.env` or secrets.
