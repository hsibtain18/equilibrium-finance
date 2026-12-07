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

## Remote

```text
origin  https://github.com/hsibtain18/equilibrium-finance.git
```

Commit locally anytime. Push when the network allows GitHub (corp may still block). Never commit `.env` or secrets.
