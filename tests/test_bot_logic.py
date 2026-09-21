"""
Tests for the full bot reply flow using mocked PRAW and DB.

No real Reddit connection or Postgres instance required —
everything is patched with unittest.mock.
"""

import pytest
import praw
import prawcore
from unittest.mock import MagicMock, patch, call, PropertyMock


# ─────────────────────────────────────────────
#  Helpers / factories
# ─────────────────────────────────────────────

def make_comment(
    comment_id="abc123",
    body="I need help me with this",
    author_name="some_user",
    subreddit_name="learnpython",
):
    """Build a realistic mock PRAW comment."""
    comment = MagicMock()
    comment.id = comment_id
    comment.body = body
    comment.author = MagicMock()
    comment.author.name = author_name
    comment.subreddit = MagicMock()
    comment.subreddit.__str__ = lambda self: subreddit_name
    return comment


def make_watcher(
    subreddits=None,
    trigger_words=None,
    responses=None,
    check_reload_return=False,
):
    """Build a mock BotDataWatcher."""
    w = MagicMock()
    w.subreddits    = subreddits    or ["learnpython"]
    w.trigger_words = trigger_words or ["help me"]
    w.responses     = responses     or ["Here to help!"]
    w.check_reload.return_value = check_reload_return
    return w


# ─────────────────────────────────────────────
#  contains_trigger (pure unit tests)
# ─────────────────────────────────────────────
class TestContainsTrigger:
    """Exhaustive unit tests for the trigger-detection helper."""

    def setup_method(self):
        from redditbot.bot import contains_trigger
        self.fn = contains_trigger

    def test_single_word_match(self):
        assert self.fn("help me please", ["help me"]) is True

    def test_no_match(self):
        assert self.fn("all good here", ["help me"]) is False

    def test_case_insensitive_text(self):
        assert self.fn("HELP ME NOW", ["help me"]) is True

    def test_case_insensitive_trigger(self):
        assert self.fn("help me now", ["HELP ME"]) is True

    def test_multi_word_phrase(self):
        assert self.fn("I am confused about this", ["confused about"]) is True

    def test_first_of_multiple_triggers_matches(self):
        assert self.fn("help me please", ["help me", "how do I"]) is True

    def test_last_of_multiple_triggers_matches(self):
        assert self.fn("how do I fix this", ["help me", "how do I"]) is True

    def test_empty_triggers_list(self):
        assert self.fn("help me", []) is False

    def test_empty_text(self):
        assert self.fn("", ["help me"]) is False

    def test_both_empty(self):
        assert self.fn("", []) is False

    def test_trigger_as_substring(self):
        assert self.fn("can anyone know the answer?", ["anyone know"]) is True

    def test_no_partial_word_false_positive(self):
        # "helper" should NOT match "help me"
        assert self.fn("I am a helper", ["help me"]) is False


# ─────────────────────────────────────────────
#  build_reddit
# ─────────────────────────────────────────────
class TestBuildReddit:
    def test_uses_config_credentials(self):
        with patch("redditbot.bot.praw.Reddit") as mock_reddit, \
             patch("redditbot.bot.config") as mock_config:
            mock_config.REDDIT_CLIENT_ID     = "cid"
            mock_config.REDDIT_CLIENT_SECRET = "csec"
            mock_config.REDDIT_USERNAME      = "bot_user"
            mock_config.REDDIT_PASSWORD      = "pass"
            mock_config.REDDIT_USER_AGENT    = "agent"

            from redditbot.bot import build_reddit
            build_reddit()

            mock_reddit.assert_called_once_with(
                client_id="cid",
                client_secret="csec",
                username="bot_user",
                password="pass",
                user_agent="agent",
            )

    def test_returns_reddit_instance(self):
        with patch("redditbot.bot.praw.Reddit") as mock_reddit, \
             patch("redditbot.bot.config"):
            instance = MagicMock()
            mock_reddit.return_value = instance
            from redditbot.bot import build_reddit
            result = build_reddit()
            assert result is instance


# ─────────────────────────────────────────────
#  build_stream
# ─────────────────────────────────────────────
class TestBuildStream:
    def test_joins_subreddits_with_plus(self):
        reddit = MagicMock()
        from redditbot.bot import build_stream
        build_stream(reddit, ["python", "django", "flask"])
        reddit.subreddit.assert_called_once_with("python+django+flask")

    def test_calls_stream_comments(self):
        reddit = MagicMock()
        from redditbot.bot import build_stream
        build_stream(reddit, ["learnpython"])
        reddit.subreddit().stream.comments.assert_called_once_with(skip_existing=True)

    def test_single_subreddit(self):
        reddit = MagicMock()
        from redditbot.bot import build_stream
        build_stream(reddit, ["python"])
        reddit.subreddit.assert_called_once_with("python")


# ─────────────────────────────────────────────
#  Core reply flow
# ─────────────────────────────────────────────
class TestReplyFlow:
    """
    Tests for the main comment-processing loop.
    We inject a fake stream of comments and assert correct behaviour.
    """

    def _run_once(self, comments, watcher=None, replied_ids=None, bot_username="my_bot"):
        """
        Drive the bot's inner loop with a fixed list of comments then
        raise KeyboardInterrupt to stop the outer while-loop cleanly.
        """
        from redditbot import bot

        watcher = watcher or make_watcher()
        replied_ids = replied_ids or set()

        # The stream yields our comments then raises KeyboardInterrupt
        stream = iter(comments + [KeyboardInterrupt()])

        def fake_stream_iter():
            for item in stream:
                if isinstance(item, type) and issubclass(item, BaseException):
                    raise item()
                elif isinstance(item, BaseException):
                    raise item
                yield item

        reddit = MagicMock()
        reddit.subreddit().stream.comments.return_value = fake_stream_iter()

        with patch.object(bot, "build_reddit", return_value=reddit), \
             patch.object(bot, "load_replied_ids", return_value=replied_ids), \
             patch.object(bot, "save_replied_id") as mock_save, \
             patch.object(bot.config, "BotDataWatcher", return_value=watcher), \
             patch.object(bot.config, "REDDIT_USERNAME", bot_username), \
             patch("redditbot.bot.build_stream", return_value=fake_stream_iter()):
            bot.run()

        return mock_save

    # ── Happy path ──────────────────────────────────────────────────────────
    def test_replies_to_triggered_comment(self):
        comment = make_comment(body="help me understand this")
        watcher = make_watcher(trigger_words=["help me"], responses=["Sure!"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        comment.reply.assert_called_once_with("Sure!")
        mock_save.assert_called_once()

    def test_saves_correct_metadata(self):
        comment = make_comment(
            comment_id="xyz99",
            body="help me please",
            author_name="alice",
            subreddit_name="python",
        )
        watcher = make_watcher(trigger_words=["help me"], responses=["Sure!"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        mock_save.assert_called_once_with(
            "xyz99",
            subreddit="python",
            trigger="help me",
            author="alice",
            response="Sure!",
        )

    def test_no_reply_when_no_trigger(self):
        comment = make_comment(body="everything is totally fine here")
        watcher = make_watcher(trigger_words=["help me"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        comment.reply.assert_not_called()
        mock_save.assert_not_called()

    # ── Deduplication ───────────────────────────────────────────────────────
    def test_skips_already_replied_comment(self):
        comment = make_comment(comment_id="already_done", body="help me!")
        watcher = make_watcher(trigger_words=["help me"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value={"already_done"}), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        comment.reply.assert_not_called()
        mock_save.assert_not_called()

    def test_does_not_reply_twice_in_same_session(self):
        """Two identical comments in the stream — only the first gets a reply."""
        c1 = make_comment(comment_id="dup", body="help me!")
        c2 = make_comment(comment_id="dup", body="help me!")
        watcher = make_watcher(trigger_words=["help me"], responses=["Sure!"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id"), \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([c1, c2, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        assert c1.reply.call_count == 1

    # ── Self-reply guard ────────────────────────────────────────────────────
    def test_skips_own_comments(self):
        comment = make_comment(body="help me!", author_name="MY_BOT")
        watcher = make_watcher(trigger_words=["help me"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        comment.reply.assert_not_called()
        mock_save.assert_not_called()

    def test_self_check_is_case_insensitive(self):
        """Bot username check should be case-insensitive."""
        comment = make_comment(body="help me!", author_name="My_Bot")
        watcher = make_watcher(trigger_words=["help me"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        comment.reply.assert_not_called()

    # ── API error handling ──────────────────────────────────────────────────
    def test_api_error_does_not_save_reply(self):
        """If comment.reply() raises APIException, the ID must NOT be persisted."""
        comment = make_comment(body="help me!")
        comment.reply.side_effect = praw.exceptions.APIException(
            error_type="RATELIMIT", message="take a break", field=""
        )
        watcher = make_watcher(trigger_words=["help me"], responses=["Sure!"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        mock_save.assert_not_called()

    # ── Random response selection ────────────────────────────────────────────
    def test_response_is_chosen_from_list(self):
        comment = make_comment(body="help me!")
        responses = ["Response A", "Response B", "Response C"]
        watcher = make_watcher(trigger_words=["help me"], responses=responses)

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id"), \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        actual_reply = comment.reply.call_args[0][0]
        assert actual_reply in responses

    def test_random_choice_uses_full_list(self):
        """Patch random.choice to verify it receives the full response list."""
        comment = make_comment(body="help me!")
        responses = ["A", "B", "C"]
        watcher = make_watcher(trigger_words=["help me"], responses=responses)

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id"), \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.random.choice", return_value="A") as mock_choice, \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        mock_choice.assert_called_once_with(responses)

    # ── Multiple comments in stream ─────────────────────────────────────────
    def test_processes_multiple_triggered_comments(self):
        comments = [
            make_comment(comment_id="c1", body="help me with A"),
            make_comment(comment_id="c2", body="help me with B"),
            make_comment(comment_id="c3", body="no trigger here"),
        ]
        watcher = make_watcher(trigger_words=["help me"], responses=["Sure!"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter(comments + [KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        comments[0].reply.assert_called_once()
        comments[1].reply.assert_called_once()
        comments[2].reply.assert_not_called()
        assert mock_save.call_count == 2

    # ── Trigger matching — correct trigger saved ────────────────────────────
    def test_saves_first_matching_trigger(self):
        comment = make_comment(body="how do I fix this confusing error")
        watcher = make_watcher(
            trigger_words=["help me", "how do I", "confused about"],
            responses=["Here!"],
        )

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        _, kwargs = mock_save.call_args
        assert kwargs["trigger"] == "how do I"

    # ── Error recovery ──────────────────────────────────────────────────────
    def test_server_error_triggers_sleep_and_retry(self):
        """ServerError should be caught, sleep called, then loop retries."""
        call_count = {"n": 0}

        def stream_factory(*a, **kw):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise prawcore.exceptions.ServerError(MagicMock())
            raise KeyboardInterrupt()

        watcher = make_watcher()

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id"), \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.config.STREAM_PAUSE_ON_ERROR", 0), \
             patch("redditbot.bot.time.sleep") as mock_sleep, \
             patch("redditbot.bot.build_stream", side_effect=stream_factory):
            from redditbot import bot
            bot.run()

        mock_sleep.assert_called_once_with(0)

    def test_network_error_triggers_sleep_and_retry(self):
        call_count = {"n": 0}

        def stream_factory(*a, **kw):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise prawcore.exceptions.RequestException(MagicMock())
            raise KeyboardInterrupt()

        watcher = make_watcher()

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id"), \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.config.STREAM_PAUSE_ON_ERROR", 0), \
             patch("redditbot.bot.time.sleep") as mock_sleep, \
             patch("redditbot.bot.build_stream", side_effect=stream_factory):
            from redditbot import bot
            bot.run()

        mock_sleep.assert_called_once_with(0)

    # ── Anonymous author guard ───────────────────────────────────────────────
    def test_skips_blocked_user(self):
        """Bot must not reply to usernames on the blocklist."""
        comment = make_comment(body="help me!", author_name="spambot123")
        watcher = make_watcher(trigger_words=["help me"], responses=["Sure!"])
        watcher.blocked_users = ["spambot123"]

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        comment.reply.assert_not_called()
        mock_save.assert_not_called()

    def test_blocklist_check_is_case_insensitive(self):
        """Blocked user 'SpamBot' should match comment author 'spambot'."""
        comment = make_comment(body="help me!", author_name="SpamBot")
        watcher = make_watcher(trigger_words=["help me"], responses=["Sure!"])
        watcher.blocked_users = ["spambot"]

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        comment.reply.assert_not_called()

    def test_non_blocked_user_still_gets_reply(self):
        """Non-blocked users should still receive replies normally."""
        comment = make_comment(body="help me!", author_name="good_user")
        watcher = make_watcher(trigger_words=["help me"], responses=["Sure!"])
        watcher.blocked_users = ["spambot"]

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id"), \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        comment.reply.assert_called_once_with("Sure!")

    def test_handles_deleted_author_gracefully(self):
        """comment.author can be None for deleted accounts — must not crash."""
        comment = make_comment(body="help me!")
        comment.author = None  # simulate deleted Reddit account
        watcher = make_watcher(trigger_words=["help me"], responses=["Sure!"])

        with patch("redditbot.bot.build_reddit"), \
             patch("redditbot.bot.load_replied_ids", return_value=set()), \
             patch("redditbot.bot.save_replied_id") as mock_save, \
             patch("redditbot.bot.config.BotDataWatcher", return_value=watcher), \
             patch("redditbot.bot.config.REDDIT_USERNAME", "my_bot"), \
             patch("redditbot.bot.build_stream", return_value=iter([comment, KeyboardInterrupt()])):
            from redditbot import bot
            bot.run()

        # Should still reply (anonymous comments are fine)
        comment.reply.assert_called_once_with("Sure!")
        # author should be saved as None
        _, kwargs = mock_save.call_args
        assert kwargs["author"] is None
