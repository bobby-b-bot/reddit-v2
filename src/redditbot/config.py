# ─────────────────────────────────────────────
#  Reddit Bot — Configuration
# ─────────────────────────────────────────────
import logging
import os
import time

from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger(__name__)

# ── Reddit API credentials (set these in .env) ──
REDDIT_CLIENT_ID     = os.getenv("REDDIT_CLIENT_ID", "YOUR_CLIENT_ID")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET", "YOUR_CLIENT_SECRET")
REDDIT_USERNAME      = os.getenv("REDDIT_USERNAME", "YOUR_BOT_USERNAME")
REDDIT_PASSWORD      = os.getenv("REDDIT_PASSWORD", "YOUR_BOT_PASSWORD")
REDDIT_USER_AGENT    = os.getenv("REDDIT_USER_AGENT", "python:reddit-trigger-bot:v1.0 (by /u/YOUR_BOT_USERNAME)")

# ── Behaviour ──
STREAM_PAUSE_ON_ERROR = 60   # seconds to wait after an API error

# ── How often (in seconds) the DBWatcher polls Postgres for config changes ──
DB_POLL_INTERVAL = float(os.getenv("DB_POLL_INTERVAL", "10"))


# ─────────────────────────────────────────────
#  Hot-reload watcher (Postgres-backed)
# ─────────────────────────────────────────────
class BotDataWatcher:
    """
    Polls the bot_config table in Postgres every DB_POLL_INTERVAL seconds.
    When any row's updated_at changes, reloads all three config lists.

    Usage:
        watcher = BotDataWatcher()
        ...
        watcher.check_reload()   # call this in your main loop
        triggers   = watcher.trigger_words
        responses  = watcher.responses
        subreddits = watcher.subreddits
    """

    def __init__(self) -> None:
        self.subreddits:    list[str] = []
        self.trigger_words: list[str] = []
        self.responses:     list[str] = []
        self.blocked_users: list[str] = []
        self._last_timestamps: dict[str, float] = {}
        self._last_poll: float = 0.0
        # Load immediately on startup
        self._reload()

    def check_reload(self) -> bool:
        """
        If DB_POLL_INTERVAL has elapsed, query updated_at timestamps.
        Reload and return True if anything changed; otherwise return False.
        """
        now = time.monotonic()
        if now - self._last_poll < DB_POLL_INTERVAL:
            return False
        self._last_poll = now

        try:
            from redditbot import db
            current = db.get_config_updated_at()
        except Exception as e:
            log.warning("DB poll failed (%s) — keeping previous config.", e)
            return False

        if current != self._last_timestamps:
            self._reload()
            return True
        return False

    def _reload(self) -> None:
        """Query Postgres and refresh in-memory config."""
        try:
            from redditbot import db
            subreddits, trigger_words, responses, blocked_users = db.load_bot_data()
            self.subreddits    = subreddits
            self.trigger_words = trigger_words
            self.responses     = responses
            self.blocked_users = blocked_users
            self._last_timestamps = db.get_config_updated_at()
            self._last_poll = time.monotonic()
            log.info("🔄 Bot config reloaded from Postgres.")
        except Exception as e:
            if self.subreddits:
                log.warning("Failed to reload config from DB (%s) — keeping previous data.", e)
            else:
                raise
