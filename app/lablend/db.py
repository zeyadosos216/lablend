"""Database engine, sessions and schema setup (PostgreSQL)."""

import logging
import time

from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

log = logging.getLogger("lablend.db")

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=5, max_overflow=5)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: one database session per request."""
    with SessionLocal() as db:
        yield db


# Two bookings for the same item may not overlap in time while they are
# pending or approved. Enforcing this inside PostgreSQL (not only in Python)
# means two users clicking "Book" at the same moment cannot both succeed.
_NO_OVERLAP_CONSTRAINT = """
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'bookings_no_overlap') THEN
    ALTER TABLE bookings ADD CONSTRAINT bookings_no_overlap
      EXCLUDE USING gist (
        equipment_id WITH =,
        tstzrange(start_at, end_at, '[)') WITH &&
      ) WHERE (status IN ('pending', 'approved'));
  END IF;
END
$$;
"""


def wait_for_db(attempts: int = 30, delay: float = 2.0) -> None:
    for attempt in range(1, attempts + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except OperationalError:
            log.warning("Database not ready (attempt %s/%s), retrying in %ss", attempt, attempts, delay)
            time.sleep(delay)
    raise RuntimeError("Database did not become available")


def init_db() -> None:
    from . import models  # noqa: F401  (registers the tables)

    wait_for_db()
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text(_NO_OVERLAP_CONSTRAINT))
    log.info("Database schema ready")
