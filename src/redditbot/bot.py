"""
Reddit Trigger Bot
──────────────────
Monitors a list of subreddits for trigger words in new comments.
When a trigger is found, it replies with a random pre-approved message
and records the comment ID so it never replies twice.
"""

import logging
import random
import time

import praw
import prawcore

from redditbot import config, db, bot_state

# ─────────────────────────────────────────────
#  Logging
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [%(levelname)s]  %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)


# ─────────────────────────────────────────────
#  Persistence helpers (Postgres-backed)
# ─────────────────────────────────────────────
def load_replied_ids() -> set[str]:
    """Load already-replied comment IDs from Postgres."""
    return db.load_replied_ids()


def save_replied_id(comment_id: str) -> None:
    """Persist a replied comment ID to Postgres."""
    db.save_replied_id(comment_id)


# ─────────────────────────────────────────────
#  Trigger detection
# ─────────────────────────────────────────────
def contains_trigger(text: str, triggers: list[str]) -> bool:
    """Return True if *text* contains any of the trigger words/phrases (case-insensitive)."""
    lower = text.lower()
    return any(trigger.lower() in lower for trigger in triggers)


# ─────────────────────────────────────────────
#  Reddit client
# ─────────────────────────────────────────────
def build_reddit() -> praw.Reddit:
    """Instantiate and return an authenticated Reddit client."""
    reddit = praw.Reddit(
        client_id=config.REDDIT_CLIENT_ID,
        client_secret=config.REDDIT_CLIENT_SECRET,
        username=config.REDDIT_USERNAME,
        password=config.REDDIT_PASSWORD,
        user_agent=config.REDDIT_USER_AGENT,
    )
    log.info("Authenticated as u/%s", reddit.user.me())
    return reddit


# ─────────────────────────────────────────────
#  Main loop
# ─────────────────────────────────────────────
def build_stream(reddit: praw.Reddit, subreddits: list[str]):
    """Create a new comment stream for the given subreddit list."""
    subreddit_str = "+".join(subreddits)
    log.info("📡 Opening stream for: r/%s", subreddit_str)
    return reddit.subreddit(subreddit_str).stream.comments(skip_existing=True)


def run() -> None:
    reddit = build_reddit()
    replied_ids = load_replied_ids()

    # ── Set up hot-reload watcher — loads bot_data.json immediately ──
    watcher = config.BotDataWatcher()

    log.info("Trigger words: %s", watcher.trigger_words)
    log.info("(Edit config via the Web UI — all changes apply instantly without restart)")

    while True:
        # ── Build (or rebuild) the stream using the current subreddit list ──
        active_subreddits = list(watcher.subreddits)
        stream = build_stream(reddit, active_subreddits)

        try:
            for comment in stream:
                # ── Heartbeat: record that the stream loop is alive ──
                bot_state.tick()

                # ── Hot-reload: pick up any changes to bot_data.json ──
                reloaded = watcher.check_reload()

                # ── If subreddits changed, break inner loop to rebuild stream ──
                if reloaded and watcher.subreddits != active_subreddits:
                    log.info(
                        "🔄 Subreddit list changed %s → %s — restarting stream.",
                        active_subreddits,
                        watcher.subreddits,
                    )
                    break  # exits the for-loop; outer while rebuilds the stream

                # ── Skip if we already replied ──
                if comment.id in replied_ids:
                    continue

                # ── Skip our own comments ──
                if comment.author and comment.author.name.lower() == config.REDDIT_USERNAME.lower():
                    continue

                # ── Skip blocked users ──
                if comment.author:
                    author_lower = comment.author.name.lower()
                    if any(u.lower() == author_lower for u in watcher.blocked_users):
                        log.info("Skipping blocked user u/%s", comment.author)
                        continue

                # ── Check for trigger words (always uses latest data) ──
                if not contains_trigger(comment.body, watcher.trigger_words):
                    continue

                # ── Choose a random response from latest data ──
                response = random.choice(watcher.responses)
                log.info(
                    "Trigger found in comment %s by u/%s in r/%s",
                    comment.id,
                    comment.author,
                    comment.subreddit,
                )

                try:
                    comment.reply(response)
                    log.info("Replied to comment %s: %r", comment.id, response[:60])
                except praw.exceptions.APIException as api_err:
                    log.warning("Reddit API error while replying to %s: %s", comment.id, api_err)
                    # Don't mark as replied so we can retry next run
                    continue

                # ── Persist the ID + metadata for analytics ──
                replied_ids.add(comment.id)
                # Find which trigger word matched
                matched_trigger = next(
                    (t for t in watcher.trigger_words if t.lower() in comment.body.lower()),
                    None,
                )
                save_replied_id(
                    comment.id,
                    subreddit = str(comment.subreddit),
                    trigger   = matched_trigger,
                    author    = str(comment.author) if comment.author else None,
                    response  = response,
                )

        except prawcore.exceptions.ServerError as e:
            log.error("Reddit server error: %s — retrying in %ds", e, config.STREAM_PAUSE_ON_ERROR)
            time.sleep(config.STREAM_PAUSE_ON_ERROR)

        except prawcore.exceptions.RequestException as e:
            log.error("Network error: %s — retrying in %ds", e, config.STREAM_PAUSE_ON_ERROR)
            time.sleep(config.STREAM_PAUSE_ON_ERROR)

        except KeyboardInterrupt:
            log.info("Bot stopped by user.")
            break

        except Exception as e:  # noqa: BLE001
            log.exception("Unexpected error: %s — retrying in %ds", e, config.STREAM_PAUSE_ON_ERROR)
            time.sleep(config.STREAM_PAUSE_ON_ERROR)


# ─────────────────────────────────────────────
#  Entry point
# ─────────────────────────────────────────────
if __name__ == "__main__":
    run()
