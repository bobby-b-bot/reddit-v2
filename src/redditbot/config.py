"""
Static settings, read once from the environment (and .env if present).

Bot behaviour that is edited at runtime (subreddits, triggers, responses,
blocked users) lives in Postgres instead — see redditbot.watcher.
"""

import logging
import os
import re
from collections.abc import Mapping

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


# ── Reddit API credentials (required) ──
REDDIT_CLIENT_ID     = os.getenv("REDDIT_CLIENT_ID", "")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET", "")
REDDIT_USERNAME      = os.getenv("REDDIT_USERNAME", "")
REDDIT_PASSWORD      = os.getenv("REDDIT_PASSWORD", "")
REDDIT_USER_AGENT    = os.getenv("REDDIT_USER_AGENT") or (
    f"python:reddit-trigger-bot:v1.0 (by /u/{REDDIT_USERNAME or 'unknown'})"
)

_REQUIRED = ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USERNAME", "REDDIT_PASSWORD")

# ── Behaviour ──
STREAM_PAUSE_ON_ERROR = _int("STREAM_PAUSE_ON_ERROR", 60)  # seconds to wait after an API error
STREAM_IDLE_SLEEP     = _float("STREAM_IDLE_SLEEP", 5)     # seconds to wait after an empty poll
DB_POLL_INTERVAL      = _float("DB_POLL_INTERVAL", 10)     # seconds between config polls

# ── Rate limits (0 disables a limit) ──
MAX_REPLIES_PER_HOUR       = _int("MAX_REPLIES_PER_HOUR", 20)
AUTHOR_COOLDOWN_HOURS      = _float("AUTHOR_COOLDOWN_HOURS", 24)
MAX_REPLIES_PER_SUBMISSION = _int("MAX_REPLIES_PER_SUBMISSION", 1)

# Accounts the bot never replies to, in addition to the blocklist in the DB
IGNORED_AUTHORS = {"automoderator"}

# ── Web UI ──
WEB_UI_PORT = _int("WEB_UI_PORT", 5000)
WEB_UI_HOST = os.getenv("WEB_UI_HOST", "0.0.0.0")

# ── Logging ──
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_FILE  = os.getenv("LOG_FILE", "")  # empty = log to stdout only


# ── Web UI branding (all optional) ──
BRAND_DEFAULTS = {
    "name":         "Reddit Bot",
    "tagline":      "Edit subreddits, triggers and responses live — the bot picks up changes within seconds.",
    "icon":         "🤖",
    "logo_url":     "",
    "accent_color": "#ff4500",
}
_BRAND_MAX_LEN = {"name": 60, "tagline": 200, "icon": 16, "logo_url": 2048}
_HEX_COLOR_RE  = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_LOGO_URL_RE   = re.compile(r"^https?://\S+$", re.IGNORECASE)


def branding(env: Mapping[str, str] = os.environ) -> dict[str, str]:
    """
    Web UI branding from BRAND_* variables. Invalid values are logged and
    replaced by the default, so a typo never breaks or injects into the page.
    """
    log = logging.getLogger(__name__)
    result = dict(BRAND_DEFAULTS)
    for key in BRAND_DEFAULTS:
        var = f"BRAND_{key.upper()}"
        if var not in env:
            continue
        value = env[var].strip()

        if key == "icon" and value == "":
            result[key] = ""  # explicitly hide the icon
            continue
        if value == "":
            continue
        if key in _BRAND_MAX_LEN and len(value) > _BRAND_MAX_LEN[key]:
            log.warning("%s is longer than %d characters — using the default.", var, _BRAND_MAX_LEN[key])
            continue
        if key == "accent_color" and not _HEX_COLOR_RE.match(value):
            log.warning("%s=%r is not a hex colour like #ff4500 — using the default.", var, value)
            continue
        if key == "logo_url" and not _LOGO_URL_RE.match(value):
            log.warning("%s must be an http(s):// URL — ignoring it.", var)
            continue
        result[key] = value
    return result


def missing_credentials() -> list[str]:
    """Names of required Reddit credential variables that are not set."""
    return [name for name in _REQUIRED if not globals()[name]]
