"""
Tests for the Flask Web UI endpoints.

Uses Flask's test client with the DB pool monkeypatched in,
so every test runs against a real (but isolated) Postgres DB.
"""

import json
import pytest


# ─────────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────────
VALID_PAYLOAD = {
    "subreddits":    ["learnpython", "Python"],
    "trigger_words": ["help me", "how do I"],
    "responses":     ["Here to help!", "Great question!"],
}


def _seed(client):
    """POST valid config to seed the DB before tests that need it."""
    client.post("/api/data", json=VALID_PAYLOAD)


# ─────────────────────────────────────────────
#  GET /health
# ─────────────────────────────────────────────
class TestHealth:
    """Tests for the unauthenticated /health endpoint."""

    def test_returns_200_when_healthy(self, client):
        """Bot stream active + DB reachable → 200."""
        import redditbot.bot_state as bot_state
        bot_state.tick()
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_status_ok_when_healthy(self, client):
        import redditbot.bot_state as bot_state
        bot_state.tick()
        data = client.get("/health").get_json()
        assert data["status"] == "ok"

    def test_response_has_checks_key(self, client):
        import redditbot.bot_state as bot_state
        bot_state.tick()
        data = client.get("/health").get_json()
        assert "checks" in data

    def test_checks_has_database_and_bot_stream(self, client):
        import redditbot.bot_state as bot_state
        bot_state.tick()
        checks = client.get("/health").get_json()["checks"]
        assert "database" in checks
        assert "bot_stream" in checks

    def test_database_check_ok_when_db_reachable(self, client):
        import redditbot.bot_state as bot_state
        bot_state.tick()
        checks = client.get("/health").get_json()["checks"]
        assert checks["database"]["ok"] is True

    def test_bot_stream_ok_after_tick(self, client):
        import redditbot.bot_state as bot_state
        bot_state.tick()
        checks = client.get("/health").get_json()["checks"]
        assert checks["bot_stream"]["ok"] is True
        assert checks["bot_stream"]["stale"] is False
        assert checks["bot_stream"]["last_heartbeat_seconds_ago"] is not None

    def test_returns_503_when_bot_stream_stale(self, client, monkeypatch):
        """If the bot heartbeat is stale, /health should return 503."""
        import redditbot.bot_state as bot_state
        # Force the heartbeat to appear stale
        monkeypatch.setattr(bot_state, "_last_heartbeat", 0.0)
        monkeypatch.setattr(bot_state, "HEARTBEAT_TIMEOUT", 0)
        resp = client.get("/health")
        assert resp.status_code == 503

    def test_status_degraded_when_bot_stale(self, client, monkeypatch):
        import redditbot.bot_state as bot_state
        monkeypatch.setattr(bot_state, "_last_heartbeat", 0.0)
        monkeypatch.setattr(bot_state, "HEARTBEAT_TIMEOUT", 0)
        data = client.get("/health").get_json()
        assert data["status"] == "degraded"

    def test_bot_stream_stale_flag_set(self, client, monkeypatch):
        import redditbot.bot_state as bot_state
        monkeypatch.setattr(bot_state, "_last_heartbeat", 0.0)
        monkeypatch.setattr(bot_state, "HEARTBEAT_TIMEOUT", 0)
        checks = client.get("/health").get_json()["checks"]
        assert checks["bot_stream"]["stale"] is True
        assert checks["bot_stream"]["ok"] is False

    def test_returns_503_when_bot_never_started(self, client, monkeypatch):
        """If the bot hasn't ticked yet, /health should return 503."""
        import redditbot.bot_state as bot_state
        monkeypatch.setattr(bot_state, "_last_heartbeat", None)
        resp = client.get("/health")
        assert resp.status_code == 503

    def test_returns_503_when_db_fails(self, client, monkeypatch):
        """If the DB is unreachable, /health should return 503."""
        import redditbot.bot_state as bot_state
        import redditbot.db as db
        bot_state.tick()
        monkeypatch.setattr(db, "load_bot_data", lambda: (_ for _ in ()).throw(Exception("DB down")))
        resp = client.get("/health")
        assert resp.status_code == 503

    def test_database_check_error_message_present(self, client, monkeypatch):
        import redditbot.bot_state as bot_state
        import redditbot.db as db
        bot_state.tick()
        monkeypatch.setattr(db, "load_bot_data", lambda: (_ for _ in ()).throw(Exception("connection refused")))
        checks = client.get("/health").get_json()["checks"]
        assert checks["database"]["ok"] is False
        assert "connection refused" in checks["database"]["error"]

    def test_health_requires_no_auth(self, client):
        """The /health endpoint must be accessible without credentials even when auth is enabled."""
        import redditbot.web_ui as ui
        import redditbot.bot_state as bot_state
        bot_state.tick()
        original = ui._UI_PASSWORD
        ui._UI_PASSWORD = "secret"
        try:
            resp = client.get("/health")
            assert resp.status_code != 401
        finally:
            ui._UI_PASSWORD = original


# ─────────────────────────────────────────────
#  GET /
# ─────────────────────────────────────────────
class TestIndex:
    def test_returns_200(self, client):
        resp = client.get("/")
        assert resp.status_code == 200

    def test_returns_html(self, client):
        resp = client.get("/")
        assert b"Reddit Bot" in resp.data


# ─────────────────────────────────────────────
#  GET /api/data
# ─────────────────────────────────────────────
class TestGetData:
    def test_returns_200_after_seed(self, client):
        _seed(client)
        resp = client.get("/api/data")
        assert resp.status_code == 200

    def test_response_has_required_keys(self, client):
        _seed(client)
        data = client.get("/api/data").get_json()
        assert "subreddits" in data
        assert "trigger_words" in data
        assert "responses" in data

    def test_response_matches_saved_data(self, client):
        _seed(client)
        data = client.get("/api/data").get_json()
        assert data["subreddits"] == VALID_PAYLOAD["subreddits"]
        assert data["trigger_words"] == VALID_PAYLOAD["trigger_words"]
        assert data["responses"] == VALID_PAYLOAD["responses"]


# ─────────────────────────────────────────────
#  POST /api/data
# ─────────────────────────────────────────────
class TestSaveData:
    def test_valid_payload_returns_200(self, client):
        resp = client.post("/api/data", json=VALID_PAYLOAD)
        assert resp.status_code == 200
        assert resp.get_json()["ok"] is True

    def test_response_contains_message(self, client):
        resp = client.post("/api/data", json=VALID_PAYLOAD)
        assert "message" in resp.get_json()

    def test_missing_key_returns_422(self, client):
        bad = {"subreddits": ["python"], "trigger_words": ["help"]}  # missing responses
        resp = client.post("/api/data", json=bad)
        assert resp.status_code == 422
        assert "error" in resp.get_json()

    def test_empty_list_returns_422(self, client):
        bad = {**VALID_PAYLOAD, "responses": []}
        resp = client.post("/api/data", json=bad)
        assert resp.status_code == 422

    def test_non_list_value_returns_422(self, client):
        bad = {**VALID_PAYLOAD, "subreddits": "python"}
        resp = client.post("/api/data", json=bad)
        assert resp.status_code == 422

    def test_empty_string_in_list_returns_422(self, client):
        bad = {**VALID_PAYLOAD, "trigger_words": ["help me", "   "]}
        resp = client.post("/api/data", json=bad)
        assert resp.status_code == 422

    def test_invalid_json_returns_400(self, client):
        resp = client.post("/api/data", data="not json",
                           content_type="application/json")
        assert resp.status_code == 400

    def test_strips_whitespace_from_values(self, client):
        padded = {**VALID_PAYLOAD, "subreddits": ["  learnpython  "]}
        client.post("/api/data", json=padded)
        data = client.get("/api/data").get_json()
        assert data["subreddits"] == ["learnpython"]

    def test_overwrites_previous_config(self, client):
        _seed(client)
        new_payload = {
            "subreddits":    ["worldnews"],
            "trigger_words": ["breaking"],
            "responses":     ["Thanks for sharing!"],
        }
        client.post("/api/data", json=new_payload)
        data = client.get("/api/data").get_json()
        assert data["subreddits"] == ["worldnews"]


# ─────────────────────────────────────────────
#  GET /api/stats
# ─────────────────────────────────────────────
class TestGetStats:
    def test_returns_200(self, client):
        resp = client.get("/api/stats")
        assert resp.status_code == 200

    def test_has_all_sections(self, client):
        data = client.get("/api/stats").get_json()
        expected_keys = {"overview", "by_subreddit", "by_trigger",
                         "by_hour", "by_dow", "over_time", "top_authors"}
        assert expected_keys.issubset(data.keys())

    def test_overview_structure(self, client):
        data = client.get("/api/stats").get_json()
        ov = data["overview"]
        assert "total_replies" in ov
        assert "unique_subreddits" in ov
        assert "unique_authors" in ov
        assert "first_reply" in ov
        assert "last_reply" in ov

    def test_by_hour_has_24_entries(self, client):
        data = client.get("/api/stats").get_json()
        assert len(data["by_hour"]) == 24

    def test_by_dow_has_7_entries(self, client):
        data = client.get("/api/stats").get_json()
        assert len(data["by_dow"]) == 7

    def test_days_query_param_accepted(self, client):
        resp = client.get("/api/stats?days=7")
        assert resp.status_code == 200

    def test_empty_db_returns_zero_totals(self, client):
        data = client.get("/api/stats").get_json()
        assert data["overview"]["total_replies"] == 0
        assert data["by_subreddit"] == []
        assert data["top_authors"] == []

    def test_stats_reflect_saved_replies(self, client):
        from redditbot import db
        db.save_replied_id("test1", subreddit="python",
                           trigger="help me", author="alice")
        data = client.get("/api/stats").get_json()
        assert data["overview"]["total_replies"] == 1
        assert data["by_subreddit"][0]["subreddit"] == "python"
        assert data["by_trigger"][0]["trigger"] == "help me"
        assert data["top_authors"][0]["author"] == "alice"


# ─────────────────────────────────────────────
#  Authentication
# ─────────────────────────────────────────────
class TestBlocklist:
    def test_blocked_users_in_get_response(self, client):
        _seed(client)
        data = client.get("/api/data").get_json()
        assert "blocked_users" in data
        assert isinstance(data["blocked_users"], list)

    def test_save_with_blocked_users(self, client):
        payload = {**VALID_PAYLOAD, "blocked_users": ["spambot", "troll99"]}
        resp = client.post("/api/data", json=payload)
        assert resp.status_code == 200
        data = client.get("/api/data").get_json()
        assert data["blocked_users"] == ["spambot", "troll99"]

    def test_save_with_empty_blocked_users(self, client):
        payload = {**VALID_PAYLOAD, "blocked_users": []}
        resp = client.post("/api/data", json=payload)
        assert resp.status_code == 200

    def test_save_without_blocked_users_key(self, client):
        """Omitting blocked_users entirely should still succeed."""
        resp = client.post("/api/data", json=VALID_PAYLOAD)
        assert resp.status_code == 200
        data = client.get("/api/data").get_json()
        assert data["blocked_users"] == []

    def test_blocked_users_strips_whitespace(self, client):
        payload = {**VALID_PAYLOAD, "blocked_users": ["  spambot  "]}
        client.post("/api/data", json=payload)
        data = client.get("/api/data").get_json()
        assert data["blocked_users"] == ["spambot"]

    def test_blocked_users_non_list_returns_422(self, client):
        payload = {**VALID_PAYLOAD, "blocked_users": "spambot"}
        resp = client.post("/api/data", json=payload)
        assert resp.status_code == 422

    def test_blocked_users_blank_string_returns_422(self, client):
        payload = {**VALID_PAYLOAD, "blocked_users": ["  "]}
        resp = client.post("/api/data", json=payload)
        assert resp.status_code == 422


class TestAuth:
    """
    Tests for HTTP Basic Auth.
    We patch web_ui._UI_PASSWORD directly so tests are hermetic —
    no env vars needed.
    """

    PROTECTED_ROUTES = ["/", "/api/data", "/api/stats"]

    def test_no_password_set_allows_all(self, client):
        """When WEB_UI_PASSWORD is empty, every route is open."""
        import redditbot.web_ui as ui
        original = ui._UI_PASSWORD
        ui._UI_PASSWORD = ""
        try:
            _seed(client)
            for route in self.PROTECTED_ROUTES:
                resp = client.get(route)
                assert resp.status_code != 401, f"{route} should be open"
        finally:
            ui._UI_PASSWORD = original

    def test_password_set_blocks_unauthenticated(self, client):
        """When WEB_UI_PASSWORD is set, unauthenticated requests get 401."""
        import redditbot.web_ui as ui
        original = ui._UI_PASSWORD
        ui._UI_PASSWORD = "secret"
        try:
            _seed(client)
            for route in self.PROTECTED_ROUTES:
                resp = client.get(route)
                assert resp.status_code == 401, f"{route} should require auth"
        finally:
            ui._UI_PASSWORD = original

    def test_401_includes_www_authenticate_header(self, client):
        import redditbot.web_ui as ui
        original = ui._UI_PASSWORD
        ui._UI_PASSWORD = "secret"
        try:
            resp = client.get("/")
            assert "WWW-Authenticate" in resp.headers
            assert "Basic" in resp.headers["WWW-Authenticate"]
        finally:
            ui._UI_PASSWORD = original

    def test_correct_credentials_allow_access(self, client):
        import redditbot.web_ui as ui
        orig_pass = ui._UI_PASSWORD
        orig_user = ui._UI_USERNAME
        ui._UI_PASSWORD = "secret"
        ui._UI_USERNAME = "admin"
        try:
            _seed(client)
            resp = client.get(
                "/api/data",
                headers={"Authorization": "Basic YWRtaW46c2VjcmV0"},  # admin:secret
            )
            assert resp.status_code == 200
        finally:
            ui._UI_PASSWORD = orig_pass
            ui._UI_USERNAME = orig_user

    def test_wrong_password_returns_401(self, client):
        import redditbot.web_ui as ui
        original = ui._UI_PASSWORD
        ui._UI_PASSWORD = "correct"
        try:
            resp = client.get(
                "/api/data",
                headers={"Authorization": "Basic YWRtaW46d3Jvbmc="},  # admin:wrong
            )
            assert resp.status_code == 401
        finally:
            ui._UI_PASSWORD = original

    def test_wrong_username_returns_401(self, client):
        import redditbot.web_ui as ui
        orig_pass = ui._UI_PASSWORD
        orig_user = ui._UI_USERNAME
        ui._UI_PASSWORD = "secret"
        ui._UI_USERNAME = "admin"
        try:
            resp = client.get(
                "/api/data",
                headers={"Authorization": "Basic aGFja2VyOnNlY3JldA=="},  # hacker:secret
            )
            assert resp.status_code == 401
        finally:
            ui._UI_PASSWORD = orig_pass
            ui._UI_USERNAME = orig_user

    def test_post_also_protected(self, client):
        import redditbot.web_ui as ui
        original = ui._UI_PASSWORD
        ui._UI_PASSWORD = "secret"
        try:
            resp = client.post("/api/data", json=VALID_PAYLOAD)
            assert resp.status_code == 401
        finally:
            ui._UI_PASSWORD = original


# ─────────────────────────────────────────────
#  _check_auth unit tests (no HTTP, no DB)
# ─────────────────────────────────────────────
class TestCheckAuth:
    def setup_method(self):
        import redditbot.web_ui as ui
        self._orig_user = ui._UI_USERNAME
        self._orig_pass = ui._UI_PASSWORD
        ui._UI_USERNAME = "admin"
        ui._UI_PASSWORD = "secret"
        self.check = ui._check_auth

    def teardown_method(self):
        import redditbot.web_ui as ui
        ui._UI_USERNAME = self._orig_user
        ui._UI_PASSWORD = self._orig_pass

    def test_correct_credentials(self):
        assert self.check("admin", "secret") is True

    def test_wrong_password(self):
        assert self.check("admin", "wrong") is False

    def test_wrong_username(self):
        assert self.check("hacker", "secret") is False

    def test_both_wrong(self):
        assert self.check("hacker", "wrong") is False

    def test_empty_password_attempt(self):
        assert self.check("admin", "") is False

    def test_case_sensitive_username(self):
        assert self.check("Admin", "secret") is False

    def test_case_sensitive_password(self):
        assert self.check("admin", "Secret") is False


# ─────────────────────────────────────────────
#  Validation helper (unit tests, no DB needed)
# ─────────────────────────────────────────────
class TestValidate:
    """Tests for the _validate() helper — pure unit tests, no DB."""

    def setup_method(self):
        from redditbot.web_ui import _validate
        self._validate = _validate

    def test_valid_returns_none(self):
        assert self._validate(VALID_PAYLOAD) is None

    def test_missing_key(self):
        assert self._validate({"subreddits": ["a"], "trigger_words": ["b"]}) is not None

    def test_empty_list(self):
        assert self._validate({**VALID_PAYLOAD, "responses": []}) is not None

    def test_non_list(self):
        assert self._validate({**VALID_PAYLOAD, "subreddits": "python"}) is not None

    def test_blank_string_item(self):
        assert self._validate({**VALID_PAYLOAD, "trigger_words": [""]}) is not None

    def test_whitespace_only_item(self):
        assert self._validate({**VALID_PAYLOAD, "trigger_words": ["   "]}) is not None

    def test_non_string_item(self):
        assert self._validate({**VALID_PAYLOAD, "subreddits": [123]}) is not None
