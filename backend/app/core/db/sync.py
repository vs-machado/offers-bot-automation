"""Synchronous PostgreSQL transactions shared by workers and API thread tasks."""

import os

from sqlalchemy.engine import make_url


def connect():
    """Open a transactional connection using the application's database URL."""
    import psycopg

    url = make_url(
        os.getenv(
            "DATABASE_URL", "postgresql://postgres:password@localhost:5434/offers_db"
        )
    )
    if url.get_backend_name() != "postgresql":
        raise ValueError("DATABASE_URL must point to PostgreSQL")
    return psycopg.connect(
        url.set(drivername="postgresql").render_as_string(hide_password=False),
        connect_timeout=10,
    )
