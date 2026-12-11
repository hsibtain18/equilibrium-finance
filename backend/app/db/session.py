from collections.abc import Generator

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

# The database is a long round trip away, so every avoidable round trip matters:
# - no pool_pre_ping (it costs a full "SELECT 1" round trip on every request);
#   connections are recycled before the server's idle timeout instead, and TCP
#   keepalives catch dead sockets.
engine = create_engine(
    settings.database_url,
    pool_pre_ping=False,
    pool_recycle=240,
    pool_size=10,
    max_overflow=10,
    pool_use_lifo=True,
    connect_args={"keepalives": 1, "keepalives_idle": 30, "keepalives_interval": 10, "keepalives_count": 3},
)

# Reads run in autocommit: no BEGIN before the first query and no ROLLBACK on close.
read_engine = engine.execution_options(isolation_level="AUTOCOMMIT")

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
ReadSessionLocal = sessionmaker(bind=read_engine, autocommit=False, autoflush=False)

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_db(request: Request) -> Generator[Session, None, None]:
    factory = ReadSessionLocal if request.method in SAFE_METHODS else SessionLocal
    db = factory()
    try:
        yield db
    finally:
        db.close()
