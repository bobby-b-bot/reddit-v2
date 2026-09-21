"""
db.py — Postgres persistence layer for the Reddit bot.

Schema (auto-created on first run):

  bot_config
  ──────────
  key   TEXT PRIMARY KEY   -- 'subreddits' | 'trigger_words' | 'responses'
  value JSONB NOT NULL      -- stored as a JSON array of strings
  updated_at TIMESTAMPTZ   -- set automatically on every write

  replied_comments
  ────────────────
  comment_id TEXT PRIMARY KEY
  replied_at TIMESTAMPTZ DEFAULT now()
"""

import json
import logging
import os

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)

# ── Connection pool (initialised once via init()) ──
_pool: ConnectionPool | None = None

# Default config values written to DB on first run
_DEFAULTS = {
    "subreddits":    ["learnpython", "Python", "AskReddit"],
    "trigger_words": ["help me", "anyone know", "how do I", "confused about"],
    "responses": [
        "Hey! Sounds like you might need a hand. Check out the wiki — it has tons of great resources!",
        "Great question! The community here is super helpful. Have you tried searching the subreddit first?",
        "I saw this come up before! You might find an answer by searching older posts.",
        "This is a common topic! Feel free to drop more details and someone will jump in to help.",
        "Good luck with this! The folks here are knowledgeable — you'll get an answer soon. 😊",
    ],
    "blocked_users": [],
}

_DDL = """
CREATE TABLE IF NOT EXISTS bot_config (
    key        TEXT PRIMARY KEY,
    value      JSONB        NOT NULL,
    updated_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS replied_comments (
    comment_id  TEXT        PRIMARY KEY,
    subreddit   TEXT,
    trigger     TEXT,
    author      TEXT,
    response    TEXT,
    replied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Index for fast analytics grouping
CREATE INDEX IF NOT EXISTS idx_replied_subreddit ON replied_comments (subreddit);
CREATE INDEX IF NOT EXISTS idx_replied_at        ON replied_comments (replied_at);
"""


# ─────────────────────────────────────────────
#  Init
# ─────────────────────────────────────────────
def init() -> None:
    """
    Open the connection pool, create tables, and seed defaults.
    Call once at startup before anything else.
    """
    global _pool
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError(
            "DATABASE_URL environment variable is not set. "
            "Add it to your .env file, e.g.:\n"
            "  DATABASE_URL=postgresql://user:pass@localhost:5432/reddit_bot"
        )

    log.info("Connecting to Postgres…")
    _pool = ConnectionPool(dsn, min_size=1, max_size=5, kwargs={"row_factory": dict_row})
    log.info("Postgres connection pool ready.")

    with _pool.connection() as conn:
        conn.execute(_DDL)
        conn.commit()
        _seed_defaults(conn)

    log.info("Database schema verified.")


def _seed_defaults(conn) -> None:
    """Insert default config rows only if they don't exist yet."""
    for key, value in _DEFAULTS.items():
        conn.execute(
            """
            INSERT INTO bot_config (key, value)
            VALUES (%s, %s)
            ON CONFLICT (key) DO NOTHING
            """,
            (key, json.dumps(value)),
        )
    conn.commit()


def _get_pool() -> ConnectionPool:
    if _pool is None:
        raise RuntimeError("Database not initialised — call db.init() first.")
    return _pool


# ─────────────────────────────────────────────
#  Bot config (subreddits / triggers / responses)
# ─────────────────────────────────────────────
def load_bot_data() -> tuple[list[str], list[str], list[str], list[str]]:
    """Return (subreddits, trigger_words, responses, blocked_users) from the DB."""
    with _get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT key, value FROM bot_config WHERE key = ANY(%s)",
            (["subreddits", "trigger_words", "responses", "blocked_users"],),
        ).fetchall()

    data = {row["key"]: row["value"] for row in rows}
    # These three must be non-empty
    for k in ("subreddits", "trigger_words", "responses"):
        if k not in data or not data[k]:
            raise ValueError(f"Bot config key '{k}' is missing or empty in the database.")
    # blocked_users is optional — defaults to empty list
    blocked_users = data.get("blocked_users", [])

    log.info(
        "Loaded config from DB — %d subreddit(s), %d trigger(s), %d response(s), %d blocked user(s)",
        len(data["subreddits"]),
        len(data["trigger_words"]),
        len(data["responses"]),
        len(blocked_users),
    )
    return data["subreddits"], data["trigger_words"], data["responses"], blocked_users


def save_bot_data(
    subreddits:    list[str],
    trigger_words: list[str],
    responses:     list[str],
    blocked_users: list[str] | None = None,
) -> None:
    """Upsert all config keys atomically."""
    updates = {
        "subreddits":    subreddits,
        "trigger_words": trigger_words,
        "responses":     responses,
        "blocked_users": blocked_users or [],
    }
    with _get_pool().connection() as conn:
        for key, value in updates.items():
            conn.execute(
                """
                INSERT INTO bot_config (key, value, updated_at)
                VALUES (%s, %s, now())
                ON CONFLICT (key) DO UPDATE
                    SET value      = EXCLUDED.value,
                        updated_at = now()
                """,
                (key, json.dumps(value)),
            )
        conn.commit()
    log.info("Bot config saved to DB.")


def get_config_updated_at() -> dict[str, float]:
    """
    Return a dict of {key: unix_timestamp} for all config rows.
    Used by DBWatcher to detect changes.
    """
    with _get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT key, EXTRACT(EPOCH FROM updated_at) AS ts FROM bot_config"
        ).fetchall()
    return {row["key"]: float(row["ts"]) for row in rows}


# ─────────────────────────────────────────────
#  Replied comments
# ─────────────────────────────────────────────
def load_replied_ids() -> set[str]:
    """Return the full set of already-replied comment IDs."""
    with _get_pool().connection() as conn:
        rows = conn.execute("SELECT comment_id FROM replied_comments").fetchall()
    ids = {row["comment_id"] for row in rows}
    log.info("Loaded %d replied comment ID(s) from DB.", len(ids))
    return ids


def save_replied_id(
    comment_id: str,
    subreddit:  str | None = None,
    trigger:    str | None = None,
    author:     str | None = None,
    response:   str | None = None,
) -> None:
    """Persist a single comment ID with optional metadata (no-op if already present)."""
    with _get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO replied_comments (comment_id, subreddit, trigger, author, response)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (comment_id) DO NOTHING
            """,
            (comment_id, subreddit, trigger, author, response),
        )
        conn.commit()


# ─────────────────────────────────────────────
#  Analytics queries
# ─────────────────────────────────────────────
def stats_overview() -> dict:
    """High-level totals."""
    with _get_pool().connection() as conn:
        row = conn.execute("""
            SELECT
                COUNT(*)                                         AS total_replies,
                COUNT(DISTINCT subreddit)                        AS unique_subreddits,
                COUNT(DISTINCT author)                           AS unique_authors,
                MIN(replied_at)                                  AS first_reply,
                MAX(replied_at)                                  AS last_reply
            FROM replied_comments
        """).fetchone()
    return {
        "total_replies":       row["total_replies"],
        "unique_subreddits":   row["unique_subreddits"],
        "unique_authors":      row["unique_authors"],
        "first_reply":         row["first_reply"].isoformat() if row["first_reply"] else None,
        "last_reply":          row["last_reply"].isoformat()  if row["last_reply"]  else None,
    }


def stats_by_subreddit(limit: int = 10) -> list[dict]:
    """Reply count per subreddit, descending."""
    with _get_pool().connection() as conn:
        rows = conn.execute("""
            SELECT subreddit, COUNT(*) AS replies
            FROM replied_comments
            WHERE subreddit IS NOT NULL
            GROUP BY subreddit
            ORDER BY replies DESC
            LIMIT %s
        """, (limit,)).fetchall()
    return [{"subreddit": r["subreddit"], "replies": r["replies"]} for r in rows]


def stats_by_trigger(limit: int = 10) -> list[dict]:
    """Which trigger words fire most often."""
    with _get_pool().connection() as conn:
        rows = conn.execute("""
            SELECT trigger, COUNT(*) AS hits
            FROM replied_comments
            WHERE trigger IS NOT NULL
            GROUP BY trigger
            ORDER BY hits DESC
            LIMIT %s
        """, (limit,)).fetchall()
    return [{"trigger": r["trigger"], "hits": r["hits"]} for r in rows]


def stats_by_hour() -> list[dict]:
    """Reply count grouped by hour-of-day (0–23, UTC)."""
    with _get_pool().connection() as conn:
        rows = conn.execute("""
            SELECT EXTRACT(HOUR FROM replied_at)::int AS hour,
                   COUNT(*) AS replies
            FROM replied_comments
            GROUP BY hour
            ORDER BY hour
        """).fetchall()
    # Fill in hours with zero replies
    data = {r["hour"]: r["replies"] for r in rows}
    return [{"hour": h, "replies": data.get(h, 0)} for h in range(24)]


def stats_by_day_of_week() -> list[dict]:
    """Reply count grouped by ISO day of week (1=Mon … 7=Sun)."""
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    with _get_pool().connection() as conn:
        rows = conn.execute("""
            SELECT EXTRACT(ISODOW FROM replied_at)::int AS dow,
                   COUNT(*) AS replies
            FROM replied_comments
            GROUP BY dow
            ORDER BY dow
        """).fetchall()
    data = {r["dow"]: r["replies"] for r in rows}
    return [{"day": days[d - 1], "replies": data.get(d, 0)} for d in range(1, 8)]


def stats_over_time(days: int = 30) -> list[dict]:
    """Daily reply counts for the last N days."""
    with _get_pool().connection() as conn:
        rows = conn.execute("""
            SELECT DATE(replied_at) AS day, COUNT(*) AS replies
            FROM replied_comments
            WHERE replied_at >= now() - (%s || ' days')::INTERVAL
            GROUP BY day
            ORDER BY day
        """, (str(days),)).fetchall()
    return [{"day": r["day"].isoformat(), "replies": r["replies"]} for r in rows]


def stats_top_authors(limit: int = 10) -> list[dict]:
    """Users who triggered the bot the most."""
    with _get_pool().connection() as conn:
        rows = conn.execute("""
            SELECT author, COUNT(*) AS triggers
            FROM replied_comments
            WHERE author IS NOT NULL
            GROUP BY author
            ORDER BY triggers DESC
            LIMIT %s
        """, (limit,)).fetchall()
    return [{"author": r["author"], "triggers": r["triggers"]} for r in rows]
