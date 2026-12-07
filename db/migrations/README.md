# Database migrations

- Prefer **Alembic** under `backend/alembic/` for schema changes tied to SQLAlchemy models.
- Optional raw SQL snapshots can live here for review (`NNN_description.sql`).
- `db/init/` scripts run only on **first** Postgres volume create via Docker.
