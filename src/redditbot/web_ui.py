"""
Reddit Bot — Web UI
────────────────────
A lightweight Flask app that lets you view and edit bot config
from a browser. Runs in a background thread alongside the bot.

Access at: http://localhost:5000

Password protection
───────────────────
Set WEB_UI_USERNAME and WEB_UI_PASSWORD in your .env file to enable
HTTP Basic Auth on every route. If WEB_UI_PASSWORD is not set, the
UI is open (fine for local dev, not recommended for public servers).
"""

import functools
import hashlib
import hmac
import logging
import os

from flask import Flask, jsonify, render_template, request, Response

from redditbot import db, bot_state

log = logging.getLogger(__name__)

app = Flask(__name__)

# ─────────────────────────────────────────────
#  Auth configuration
# ─────────────────────────────────────────────
_UI_USERNAME = os.environ.get("WEB_UI_USERNAME", "admin")
_UI_PASSWORD = os.environ.get("WEB_UI_PASSWORD", "")   # empty = no auth


def _check_auth(username: str, password: str) -> bool:
    """Constant-time comparison to prevent timing attacks."""
    ok_user = hmac.compare_digest(username.encode(), _UI_USERNAME.encode())
    ok_pass = hmac.compare_digest(
        hashlib.sha256(password.encode()).digest(),
        hashlib.sha256(_UI_PASSWORD.encode()).digest(),
    )
    return ok_user and ok_pass


def _auth_required(f):
    """Decorator that enforces HTTP Basic Auth when WEB_UI_PASSWORD is set."""
    @functools.wraps(f)
    def wrapper(*args, **kwargs):
        if not _UI_PASSWORD:
            # No password configured — UI is open
            return f(*args, **kwargs)
        auth = request.authorization
        if not auth or not _check_auth(auth.username, auth.password):
            return Response(
                "Authentication required.",
                401,
                {"WWW-Authenticate": 'Basic realm="Reddit Bot UI"'},
            )
        return f(*args, **kwargs)
    return wrapper


# ─────────────────────────────────────────────
#  Validation
# ─────────────────────────────────────────────
def _validate(data: dict) -> str | None:
    """Return an error message string, or None if valid."""
    # These three must be present and non-empty
    for key in ("subreddits", "trigger_words", "responses"):
        if key not in data:
            return f"Missing key: '{key}'"
        if not isinstance(data[key], list):
            return f"'{key}' must be a list"
        if len(data[key]) == 0:
            return f"'{key}' must not be empty"
        if not all(isinstance(item, str) and item.strip() for item in data[key]):
            return f"All items in '{key}' must be non-empty strings"
    # blocked_users is optional — but if present must be a list of strings
    if "blocked_users" in data:
        if not isinstance(data["blocked_users"], list):
            return "'blocked_users' must be a list"
        if not all(isinstance(item, str) and item.strip() for item in data["blocked_users"]):
            return "All items in 'blocked_users' must be non-empty strings"
    return None


# ─────────────────────────────────────────────
#  Routes
# ─────────────────────────────────────────────
@app.route("/health")
def health():
    """
    Unauthenticated readiness/liveness probe used by Docker healthcheck.
    Checks:
      1. Database connectivity — can we reach Postgres?
      2. Bot liveness — has the stream loop ticked recently?
    Returns 200 if healthy, 503 if any check fails.
    """
    checks = {}
    healthy = True

    # ── 1. Database check ──
    try:
        db.load_bot_data()
        checks["database"] = {"ok": True}
    except Exception as e:
        checks["database"] = {"ok": False, "error": str(e)}
        healthy = False

    # ── 2. Bot stream heartbeat check ──
    bot = bot_state.status()
    checks["bot_stream"] = bot
    if not bot["ok"]:
        healthy = False

    status_code = 200 if healthy else 503
    return jsonify({"status": "ok" if healthy else "degraded", "checks": checks}), status_code


@app.route("/")
@_auth_required
def index():
    return render_template("index.html")


@app.route("/api/data", methods=["GET"])
@_auth_required
def get_data():
    try:
        subreddits, trigger_words, responses, blocked_users = db.load_bot_data()
        return jsonify({
            "subreddits":    subreddits,
            "trigger_words": trigger_words,
            "responses":     responses,
            "blocked_users": blocked_users,
        })
    except Exception as e:
        log.exception("Error loading bot config from DB")
        return jsonify({"error": str(e)}), 500


@app.route("/api/data", methods=["POST"])
@_auth_required
def save_data():
    try:
        data = request.get_json(force=True)
        if data is None:
            return jsonify({"error": "Invalid JSON body"}), 400

        error = _validate(data)
        if error:
            return jsonify({"error": error}), 422

        db.save_bot_data(
            subreddits    = [s.strip() for s in data["subreddits"]],
            trigger_words = [t.strip() for t in data["trigger_words"]],
            responses     = [r.strip() for r in data["responses"]],
            blocked_users = [u.strip() for u in data.get("blocked_users", [])],
        )
        return jsonify({"ok": True, "message": "Saved to Postgres! Bot will pick up changes within 10 seconds."})

    except Exception as e:
        log.exception("Error saving bot config to DB")
        return jsonify({"error": str(e)}), 500


@app.route("/api/stats")
@_auth_required
def get_stats():
    try:
        return jsonify({
            "overview":     db.stats_overview(),
            "by_subreddit": db.stats_by_subreddit(),
            "by_trigger":   db.stats_by_trigger(),
            "by_hour":      db.stats_by_hour(),
            "by_dow":       db.stats_by_day_of_week(),
            "over_time":    db.stats_over_time(int(request.args.get("days", 30))),
            "top_authors":  db.stats_top_authors(),
        })
    except Exception as e:
        log.exception("Error fetching stats")
        return jsonify({"error": str(e)}), 500


def start(host: str = "0.0.0.0", port: int = 5000, debug: bool = False) -> None:
    """Start the Flask dev server (call from a thread)."""
    app.run(host=host, port=port, debug=debug, use_reloader=False)
