"""
Reddit Trigger Bot
──────────────────
Monitors a list of subreddits for trigger words in new comments.
When a trigger is found, it replies with a random pre-approved message
(subject to rate limits) and records the comment so it never replies twice.
"""

import functools
import logging
import random
import re
import time
from collections import OrderedDict

import praw
import praw.exceptions
import prawcore

from redditbot import bot_state, config, db
from redditbot.watcher import BotDataWatcher

log = logging.getLogger(__name__)


# ─────────────────────────────────────────────
#  Trigger detection
# ─────────────────────────────────────────────
@functools.lru_cache(maxsize=32)
def _compile_triggers(triggers: tuple[str, ...]) -> tuple[tuple[str, re.Pattern], ...]:
    """
    Compile each trigger into a case-insensitive regex that only matches whole
    words/phrases: "help me" matches "Help me!" but not "help meat" or "helpme".
    Any run of whitespace in a phrase matches any run of whitespace in the text.
    """
    compiled = []
    for trigger in triggers:
        words = trigger.split()
        if not words:
            continue
        body = r"\s+".join(re.escape(w) for w in words)
        compiled.append((trigger, re.compile(rf"(?<!\w){body}(?!\w)", re.IGNORECASE)))
    return tuple(compiled)


def find_trigger(text: str, triggers: list[str]) -> str | None:
    """Return the first trigger (in list order) found in *text*, or None."""
    for trigger, pattern in _compile_triggers(tuple(triggers)):
        if pattern.search(text):
            return trigger
    return None


def contains_trigger(text: str, triggers: list[str]) -> bool:
    return find_trigger(text, triggers) is not None


def pick_response(responses: list[str], previous: str | None = None) -> str:
    """Pick a random response, avoiding an immediate repeat when possible."""
    choices = [r for r in responses if r != previous] or responses
    return random.choice(choices)


# ─────────────────────────────────────────────
#  Reddit client
# ─────────────────────────────────────────────
def build_reddit() -> praw.Reddit:
    """Instantiate and return an authenticated Reddit client."""
    missing = config.missing_credentials()
    if missing:
        raise RuntimeError(f"Missing Reddit credentials: {', '.join(missing)} (set them in .env)")

    reddit = praw.Reddit(
        client_id=config.REDDIT_CLIENT_ID,
        client_secret=config.REDDIT_CLIENT_SECRET,
        username=config.REDDIT_USERNAME,
        password=config.REDDIT_PASSWORD,
        user_agent=config.REDDIT_USER_AGENT,
    )
    log.info("Authenticated as u/%s", reddit.user.me())
    return reddit


def build_stream(reddit: praw.Reddit, subreddits: list[str]):
    """
    Create a comment stream for the given subreddits.

    pause_after=0 makes the stream yield None whenever a poll returns no new
    comments, so the loop keeps ticking (heartbeat + hot-reload) on quiet subs.
    The caller must sleep on None: PRAW skips its own back-off in that case.
    """
    subreddit_str = "+".join(subreddits)
    log.info("📡 Opening stream for: r/%s", subreddit_str)
    return reddit.subreddit(subreddit_str).stream.comments(skip_existing=True, pause_after=0)


# ─────────────────────────────────────────────
#  Comment handling
# ─────────────────────────────────────────────
class CommentHandler:
    """Decides whether to reply to a comment, replies, and records it."""

    _RECENT_MAX = 10_000

    def __init__(self, watcher: BotDataWatcher, bot_username: str) -> None:
        self.watcher = watcher
        self.bot_username = bot_username.lower()
        self._recent: OrderedDict[str, None] = OrderedDict()  # bounded in-session dedupe cache
        self._last_response: str | None = None

    def _remember(self, comment_id: str) -> None:
        self._recent[comment_id] = None
        if len(self._recent) > self._RECENT_MAX:
            self._recent.popitem(last=False)

    def _rate_limit_reason(self, author: str | None, submission_id: str | None) -> str | None:
        per_hour, cooldown, per_thread = (
            config.MAX_REPLIES_PER_HOUR,
            config.AUTHOR_COOLDOWN_HOURS,
            config.MAX_REPLIES_PER_SUBMISSION,
        )
        if not (per_hour or cooldown or per_thread):
            return None

        counts = db.recent_reply_counts(author, submission_id, cooldown)
        if per_hour and counts["last_hour"] >= per_hour:
            return f"hourly cap of {per_hour} replies reached"
        if cooldown and author and counts["author_recent"] > 0:
            return f"already replied to u/{author} in the last {cooldown:g}h"
        if per_thread and submission_id and counts["in_submission"] >= per_thread:
            return f"thread limit of {per_thread} replies reached"
        return None

    def handle(self, comment) -> bool:
        """Process one comment. Returns True if the bot replied."""
        author = comment.author.name if comment.author else None

        if author:
            author_lower = author.lower()
            if author_lower == self.bot_username or author_lower in config.IGNORED_AUTHORS:
                return False
            if self.watcher.is_blocked(author):
                log.info("Skipping blocked user u/%s", author)
                return False

        trigger = find_trigger(comment.body, self.watcher.trigger_words)
        if trigger is None:
            return False

        if comment.id in self._recent or db.has_replied(comment.id):
            return False

        submission_id = getattr(comment, "link_id", None)
        reason = self._rate_limit_reason(author, submission_id)
        if reason:
            log.info("Trigger %r in comment %s, not replying: %s", trigger, comment.id, reason)
            return False

        response = pick_response(self.watcher.responses, self._last_response)
        log.info(
            "Trigger %r found in comment %s by u/%s in r/%s",
            trigger, comment.id, author, comment.subreddit,
        )

        try:
            comment.reply(response)
        except (praw.exceptions.RedditAPIException, prawcore.exceptions.Forbidden) as err:
            # E.g. the comment was deleted since we fetched it, the thread is
            # locked, we're rate-limited or banned. Not recorded, so it doesn't
            # count towards rate limits. The stream never yields the same
            # comment twice, so it is skipped for good, not retried.
            log.warning("Could not reply to %s: %s", comment.id, err)
            return False

        log.info("Replied to comment %s: %r", comment.id, response[:60])
        self._remember(comment.id)
        self._last_response = response

        try:
            db.save_replied_id(
                comment.id,
                subreddit=str(comment.subreddit),
                trigger=trigger,
                author=author,
                response=response,
                submission_id=submission_id,
            )
        except Exception:
            # The reply is already posted; the in-memory cache still prevents
            # a duplicate this session.
            log.exception("Replied to %s but failed to record it in the DB", comment.id)

        return True


# ─────────────────────────────────────────────
#  Main loop
# ─────────────────────────────────────────────
def run() -> None:
    reddit = build_reddit()
    watcher = BotDataWatcher()
    handler = CommentHandler(watcher, config.REDDIT_USERNAME)

    log.info("Trigger words: %s", watcher.trigger_words)
    log.info("(Edit config via the Web UI — changes apply without restart)")

    try:
        while True:
            active_subreddits = list(watcher.subreddits)
            try:
                for comment in build_stream(reddit, active_subreddits):
                    bot_state.tick()

                    if watcher.check_reload() and watcher.subreddits != active_subreddits:
                        log.info(
                            "🔄 Subreddit list changed %s → %s — restarting stream.",
                            active_subreddits, watcher.subreddits,
                        )
                        break  # outer loop rebuilds the stream

                    if comment is None:
                        # No new comments in this poll. PRAW doesn't back off
                        # when pause_after triggers, so wait before polling again.
                        time.sleep(config.STREAM_IDLE_SLEEP)
                        continue

                    handler.handle(comment)

            except prawcore.exceptions.ServerError as e:
                log.error("Reddit server error: %s — retrying in %ds", e, config.STREAM_PAUSE_ON_ERROR)
                time.sleep(config.STREAM_PAUSE_ON_ERROR)

            except prawcore.exceptions.RequestException as e:
                log.error("Network error: %s — retrying in %ds", e, config.STREAM_PAUSE_ON_ERROR)
                time.sleep(config.STREAM_PAUSE_ON_ERROR)

            except Exception as e:
                log.exception("Unexpected error: %s — retrying in %ds", e, config.STREAM_PAUSE_ON_ERROR)
                time.sleep(config.STREAM_PAUSE_ON_ERROR)

    except KeyboardInterrupt:
        log.info("Bot stopped by user.")
