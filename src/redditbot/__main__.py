"""
redditbot.__main__
──────────────────
Package entry point. Invoked by:
  python -m redditbot
  reddit-bot          (if installed via pip / pyproject.toml scripts)
  python main.py      (repo root convenience wrapper)

Bot runs in the main thread; Web UI runs in a background daemon thread.
Visit http://localhost:5000 to manage config and view analytics.
"""

import logging
import threading

from redditbot import bot, db, web_ui

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [%(levelname)s]  %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)


def main() -> None:
    # ── Initialise Postgres (creates tables, seeds defaults) ──
    db.init()

    # ── Start web UI in a background daemon thread ──
    ui_thread = threading.Thread(
        target=web_ui.start,
        kwargs={"host": "0.0.0.0", "port": 5000},
        name="WebUI",
        daemon=True,  # dies automatically when the main thread exits
    )
    ui_thread.start()
    log.info("🌐 Web UI started at http://localhost:5000")

    # ── Run the bot in the main thread (blocking) ──
    log.info("🤖 Starting Reddit bot...")
    bot.run()


if __name__ == "__main__":
    main()
