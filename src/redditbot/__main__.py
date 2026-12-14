"""
redditbot.__main__
──────────────────
Package entry point. Invoked by:
  python -m redditbot
  reddit-bot          (if installed via pip / pyproject.toml scripts)
  python main.py      (repo root convenience wrapper)

Bot runs in the main thread; Web UI runs in a background daemon thread.
"""

import logging
import sys
import threading
from pathlib import Path

from redditbot import bot, config, db, defaults, web_ui

log = logging.getLogger("redditbot")


def setup_logging() -> None:
    """Log to stdout, and also to LOG_FILE if set."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if config.LOG_FILE:
        path = Path(config.LOG_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(path, encoding="utf-8"))
    logging.basicConfig(
        level=config.LOG_LEVEL,
        format="%(asctime)s  [%(levelname)s]  %(name)s: %(message)s",
        handlers=handlers,
    )


def main() -> None:
    setup_logging()

    missing = config.missing_credentials()
    if missing:
        log.error("Missing required environment variables: %s (see .env.example)", ", ".join(missing))
        sys.exit(1)

    # Check the first-run defaults file now, so a mistake in it is a clear
    # one-line error instead of a traceback from inside db.init().
    try:
        defaults.load()
    except ValueError as err:
        log.error("%s", err)
        sys.exit(1)

    # ── Initialise Postgres (creates/migrates tables, seeds defaults) ──
    db.init()

    # ── Start web UI in a background daemon thread ──
    threading.Thread(target=web_ui.start, name="WebUI", daemon=True).start()

    # ── Run the bot in the main thread (blocking) ──
    log.info("🤖 Starting Reddit bot...")
    bot.run()


if __name__ == "__main__":
    main()
