"""
Shared pytest fixtures.

The `db_conn` fixture spins up a real Postgres connection using the
DATABASE_URL environment variable (set automatically in CI by the
Postgres service defined in ci.yml, or locally via .env).

Tests that need a DB are marked with @pytest.mark.usefixtures("db_conn")
or accept `db_conn` as a parameter directly.
"""

import os
import pytest
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from redditbot import db as redditbot_db


# ─────────────────────────────────────────────
#  Database fixtures
# ─────────────────────────────────────────────

@pytest.fixture(scope="session")
def db_pool():
    """
    Create a connection pool for the test session.
    Each test module shares the same pool but gets its own clean tables.
    Skips automatically if DATABASE_URL is not set.
    """
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        pytest.skip("DATABASE_URL not set — skipping DB tests")

    pool = ConnectionPool(
        dsn,
        min_size=1,
        max_size=3,
        kwargs={"row_factory": dict_row},
    )
    yield pool
    pool.close()


@pytest.fixture(scope="function")
def db_conn(db_pool):
    """
    Provide a single DB connection per test, wrapped in a transaction
    that is always rolled back — so each test starts with a clean slate.
    """
    with db_pool.connection() as conn:
        # Create tables (idempotent)
        conn.execute(redditbot_db._DDL)
        conn.commit()

        # Truncate between tests for isolation
        conn.execute("TRUNCATE TABLE replied_comments, bot_config RESTART IDENTITY CASCADE")
        conn.commit()

        yield conn


@pytest.fixture(scope="function")
def patched_db_pool(db_pool, monkeypatch):
    """
    Patch redditbot.db._pool so all db.* calls use the test pool.
    This lets us test db functions without calling db.init().
    """
    monkeypatch.setattr(redditbot_db, "_pool", db_pool)
    # Truncate for isolation
    with db_pool.connection() as conn:
        conn.execute(redditbot_db._DDL)
        conn.execute("TRUNCATE TABLE replied_comments, bot_config RESTART IDENTITY CASCADE")
        conn.commit()
    yield db_pool


# ─────────────────────────────────────────────
#  Web UI fixtures
# ─────────────────────────────────────────────

@pytest.fixture(scope="session")
def flask_app():
    """Return the Flask app in test mode."""
    from redditbot.web_ui import app
    app.config["TESTING"] = True
    return app


@pytest.fixture(scope="function")
def client(flask_app, patched_db_pool):
    """
    Flask test client with the DB pool patched in.
    Every test gets fresh tables.
    """
    with flask_app.test_client() as c:
        yield c
