"""
Integration tests for DB analytics queries.
Requires a real Postgres instance (DATABASE_URL env var).
These run automatically in CI via the Postgres service in ci.yml.
"""

import pytest
from redditbot import db


def _insert_reply(conn, comment_id, subreddit="learnpython", trigger="help me",
                  author="user1", response="Here to help!",
                  replied_at="2026-09-01 10:30:00+00"):
    """Helper to insert a replied_comment row directly."""
    if replied_at == "now()":
        conn.execute(
            """
            INSERT INTO replied_comments (comment_id, subreddit, trigger, author, response)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (comment_id, subreddit, trigger, author, response),
        )
    else:
        conn.execute(
            """
            INSERT INTO replied_comments (comment_id, subreddit, trigger, author, response, replied_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (comment_id, subreddit, trigger, author, response, replied_at),
        )
    conn.commit()


def _seed_config(pool):
    """Helper to seed bot_config with defaults."""
    import json
    with pool.connection() as conn:
        for key, val in db._DEFAULTS.items():
            conn.execute(
                "INSERT INTO bot_config (key, value) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (key, json.dumps(val)),
            )
        conn.commit()


# ─────────────────────────────────────────────
#  Config: load / save
# ─────────────────────────────────────────────
class TestLoadSaveBotData:
    def test_load_defaults_after_seed(self, patched_db_pool):
        _seed_config(patched_db_pool)
        subs, triggers, responses = db.load_bot_data()
        assert isinstance(subs, list) and len(subs) > 0
        assert isinstance(triggers, list) and len(triggers) > 0
        assert isinstance(responses, list) and len(responses) > 0

    def test_save_and_reload(self, patched_db_pool):
        _seed_config(patched_db_pool)
        db.save_bot_data(
            subreddits=["python", "django"],
            trigger_words=["how do I"],
            responses=["Great question!"],
        )
        subs, triggers, responses = db.load_bot_data()
        assert subs == ["python", "django"]
        assert triggers == ["how do I"]
        assert responses == ["Great question!"]

    def test_save_overwrites_existing(self, patched_db_pool):
        _seed_config(patched_db_pool)
        db.save_bot_data(["r1"], ["t1"], ["resp1"])
        db.save_bot_data(["r2"], ["t2"], ["resp2"])
        subs, triggers, responses = db.load_bot_data()
        assert subs == ["r2"]
        assert triggers == ["t2"]
        assert responses == ["resp2"]

    def test_raises_when_pool_not_init(self, monkeypatch):
        monkeypatch.setattr(db, "_pool", None)
        with pytest.raises(RuntimeError, match="not initialised"):
            db.load_bot_data()

    def test_save_and_reload_with_blocked_users(self, patched_db_pool):
        _seed_config(patched_db_pool)
        db.save_bot_data(
            subreddits=["python"],
            trigger_words=["help me"],
            responses=["Sure!"],
            blocked_users=["spambot", "troll99"],
        )
        _, _, _, blocked = db.load_bot_data()
        assert blocked == ["spambot", "troll99"]

    def test_blocked_users_defaults_to_empty(self, patched_db_pool):
        _seed_config(patched_db_pool)
        _, _, _, blocked = db.load_bot_data()
        assert blocked == []

    def test_save_with_none_blocked_users_stores_empty(self, patched_db_pool):
        _seed_config(patched_db_pool)
        db.save_bot_data(["python"], ["help"], ["Sure!"], blocked_users=None)
        _, _, _, blocked = db.load_bot_data()
        assert blocked == []


# ─────────────────────────────────────────────
#  Replied comments
# ─────────────────────────────────────────────
class TestRepliedComments:
    def test_save_and_load(self, db_conn, patched_db_pool):
        db.save_replied_id("abc123", subreddit="python", trigger="help me",
                           author="alice", response="Here!")
        ids = db.load_replied_ids()
        assert "abc123" in ids

    def test_idempotent_insert(self, db_conn, patched_db_pool):
        db.save_replied_id("dup1")
        db.save_replied_id("dup1")  # should not raise
        ids = db.load_replied_ids()
        assert ids.count("dup1") if isinstance(ids, list) else "dup1" in ids

    def test_empty_on_fresh_db(self, patched_db_pool):
        ids = db.load_replied_ids()
        assert isinstance(ids, set)
        assert len(ids) == 0


# ─────────────────────────────────────────────
#  Analytics: overview
# ─────────────────────────────────────────────
class TestStatsOverview:
    def test_empty_db(self, db_conn, patched_db_pool):
        result = db.stats_overview()
        assert result["total_replies"] == 0
        assert result["unique_subreddits"] == 0
        assert result["first_reply"] is None
        assert result["last_reply"] is None

    def test_counts_with_data(self, db_conn, patched_db_pool):
        _insert_reply(db_conn, "c1", subreddit="python", author="alice")
        _insert_reply(db_conn, "c2", subreddit="django", author="bob")
        _insert_reply(db_conn, "c3", subreddit="python", author="alice")
        result = db.stats_overview()
        assert result["total_replies"] == 3
        assert result["unique_subreddits"] == 2
        assert result["unique_authors"] == 2
        assert result["first_reply"] is not None
        assert result["last_reply"] is not None


# ─────────────────────────────────────────────
#  Analytics: by subreddit
# ─────────────────────────────────────────────
class TestStatsBySubreddit:
    def test_empty(self, db_conn, patched_db_pool):
        assert db.stats_by_subreddit() == []

    def test_ordering(self, db_conn, patched_db_pool):
        _insert_reply(db_conn, "c1", subreddit="python")
        _insert_reply(db_conn, "c2", subreddit="python")
        _insert_reply(db_conn, "c3", subreddit="django")
        result = db.stats_by_subreddit()
        assert result[0]["subreddit"] == "python"
        assert result[0]["replies"] == 2
        assert result[1]["subreddit"] == "django"
        assert result[1]["replies"] == 1

    def test_limit(self, db_conn, patched_db_pool):
        for i in range(15):
            _insert_reply(db_conn, f"c{i}", subreddit=f"sub{i}")
        result = db.stats_by_subreddit(limit=5)
        assert len(result) == 5

    def test_null_subreddits_excluded(self, db_conn, patched_db_pool):
        _insert_reply(db_conn, "c1", subreddit=None)
        result = db.stats_by_subreddit()
        assert result == []


# ─────────────────────────────────────────────
#  Analytics: by trigger
# ─────────────────────────────────────────────
class TestStatsByTrigger:
    def test_empty(self, db_conn, patched_db_pool):
        assert db.stats_by_trigger() == []

    def test_counts(self, db_conn, patched_db_pool):
        _insert_reply(db_conn, "c1", trigger="help me")
        _insert_reply(db_conn, "c2", trigger="help me")
        _insert_reply(db_conn, "c3", trigger="how do I")
        result = db.stats_by_trigger()
        assert result[0]["trigger"] == "help me"
        assert result[0]["hits"] == 2

    def test_null_triggers_excluded(self, db_conn, patched_db_pool):
        _insert_reply(db_conn, "c1", trigger=None)
        assert db.stats_by_trigger() == []


# ─────────────────────────────────────────────
#  Analytics: by hour
# ─────────────────────────────────────────────
class TestStatsByHour:
    def test_always_returns_24_buckets(self, db_conn, patched_db_pool):
        result = db.stats_by_hour()
        assert len(result) == 24
        assert all("hour" in r and "replies" in r for r in result)
        assert result[0]["hour"] == 0
        assert result[23]["hour"] == 23

    def test_zero_for_empty_hours(self, db_conn, patched_db_pool):
        result = db.stats_by_hour()
        assert all(r["replies"] == 0 for r in result)

    def test_counts_at_correct_hour(self, db_conn, patched_db_pool):
        _insert_reply(db_conn, "c1", replied_at="2026-09-01 14:00:00+00")
        _insert_reply(db_conn, "c2", replied_at="2026-09-01 14:30:00+00")
        _insert_reply(db_conn, "c3", replied_at="2026-09-01 09:00:00+00")
        result = db.stats_by_hour()
        assert result[14]["replies"] == 2
        assert result[9]["replies"] == 1


# ─────────────────────────────────────────────
#  Analytics: by day of week
# ─────────────────────────────────────────────
class TestStatsByDayOfWeek:
    def test_always_returns_7_days(self, db_conn, patched_db_pool):
        result = db.stats_by_day_of_week()
        assert len(result) == 7
        assert [r["day"] for r in result] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    def test_counts_on_correct_day(self, db_conn, patched_db_pool):
        # 2026-09-07 is a Monday (ISO dow = 1)
        _insert_reply(db_conn, "c1", replied_at="2026-09-07 10:00:00+00")
        _insert_reply(db_conn, "c2", replied_at="2026-09-07 12:00:00+00")
        result = db.stats_by_day_of_week()
        monday = next(r for r in result if r["day"] == "Mon")
        assert monday["replies"] == 2


# ─────────────────────────────────────────────
#  Analytics: over time
# ─────────────────────────────────────────────
class TestStatsOverTime:
    def test_empty(self, db_conn, patched_db_pool):
        result = db.stats_over_time(days=30)
        assert result == []

    def test_only_includes_recent_data(self, db_conn, patched_db_pool):
        # Old comment (outside window)
        _insert_reply(db_conn, "old", replied_at="2020-01-01 10:00:00+00")
        # Recent comment (within 30-day window of now)
        _insert_reply(db_conn, "new", replied_at="now()")
        result = db.stats_over_time(days=30)
        # Only the recent one should appear
        assert len(result) == 1

    def test_groups_by_day(self, db_conn, patched_db_pool):
        _insert_reply(db_conn, "c1", replied_at="now()")
        _insert_reply(db_conn, "c2", replied_at="now()")
        result = db.stats_over_time(days=30)
        assert result[0]["replies"] == 2


# ─────────────────────────────────────────────
#  Analytics: top authors
# ─────────────────────────────────────────────
class TestStatsTopAuthors:
    def test_empty(self, db_conn, patched_db_pool):
        assert db.stats_top_authors() == []

    def test_ordering(self, db_conn, patched_db_pool):
        _insert_reply(db_conn, "c1", author="alice")
        _insert_reply(db_conn, "c2", author="alice")
        _insert_reply(db_conn, "c3", author="bob")
        result = db.stats_top_authors()
        assert result[0]["author"] == "alice"
        assert result[0]["triggers"] == 2

    def test_null_authors_excluded(self, db_conn, patched_db_pool):
        _insert_reply(db_conn, "c1", author=None)
        assert db.stats_top_authors() == []

    def test_limit(self, db_conn, patched_db_pool):
        for i in range(15):
            _insert_reply(db_conn, f"c{i}", author=f"user{i}")
        result = db.stats_top_authors(limit=5)
        assert len(result) == 5


# ─────────────────────────────────────────────
#  get_config_updated_at
# ─────────────────────────────────────────────
class TestGetConfigUpdatedAt:
    def test_returns_dict_of_floats(self, patched_db_pool):
        _seed_config(patched_db_pool)
        result = db.get_config_updated_at()
        assert isinstance(result, dict)
        for key in ("subreddits", "trigger_words", "responses"):
            assert key in result
            assert isinstance(result[key], float)
