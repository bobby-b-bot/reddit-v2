"""Tests for trigger matching and response selection (pure functions)."""

from unittest.mock import patch

import pytest

from redditbot.bot import contains_trigger, find_trigger, pick_response


class TestContainsTrigger:
    def test_exact_match(self):
        assert contains_trigger("help me please", ["help me"]) is True

    def test_case_insensitive_text(self):
        assert contains_trigger("HELP ME please", ["help me"]) is True

    def test_case_insensitive_trigger(self):
        assert contains_trigger("help me now", ["HELP ME"]) is True

    def test_phrase_in_middle(self):
        assert contains_trigger("I am confused about Python", ["confused about"]) is True

    def test_no_match(self):
        assert contains_trigger("everything is fine", ["help me", "anyone know"]) is False

    def test_empty_triggers(self):
        assert contains_trigger("help me", []) is False

    def test_empty_text(self):
        assert contains_trigger("", ["help me"]) is False

    def test_blank_trigger_ignored(self):
        assert contains_trigger("anything", ["   "]) is False

    def test_punctuation_around_trigger(self):
        assert contains_trigger("Please, help me!", ["help me"]) is True
        assert contains_trigger('"how do I" do this?', ["how do I"]) is True

    def test_trigger_at_start_and_end(self):
        assert contains_trigger("help me", ["help me"]) is True

    def test_flexible_whitespace(self):
        assert contains_trigger("help\n  me", ["help me"]) is True

    @pytest.mark.parametrize("text", [
        "I am a helper",
        "help meat is tasty",
        "helpme",
        "how do iterate over this",
        "companyone know",
    ])
    def test_no_partial_word_matches(self, text):
        assert contains_trigger(text, ["help me", "how do I", "anyone know"]) is False

    def test_trigger_with_regex_characters(self):
        assert contains_trigger("I love c++ so much", ["c++"]) is True
        assert contains_trigger("I love c so much", ["c++"]) is False


class TestFindTrigger:
    def test_returns_matched_trigger(self):
        assert find_trigger("how do I fix this", ["help me", "how do I"]) == "how do I"

    def test_returns_first_in_list_order(self):
        text = "help me, how do I fix this"
        assert find_trigger(text, ["how do I", "help me"]) == "how do I"

    def test_returns_original_casing(self):
        assert find_trigger("HELP ME", ["Help Me"]) == "Help Me"

    def test_none_when_no_match(self):
        assert find_trigger("all good", ["help me"]) is None


class TestPickResponse:
    def test_picks_from_list(self):
        assert pick_response(["a", "b", "c"]) in {"a", "b", "c"}

    def test_avoids_previous(self):
        for _ in range(50):
            assert pick_response(["a", "b"], previous="a") == "b"

    def test_single_response_can_repeat(self):
        assert pick_response(["only"], previous="only") == "only"

    def test_previous_not_in_list(self):
        with patch("redditbot.bot.random.choice", side_effect=lambda xs: xs[0]) as choice:
            pick_response(["a", "b"], previous="zzz")
        choice.assert_called_once_with(["a", "b"])
