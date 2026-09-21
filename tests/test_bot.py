"""
Tests for core bot logic.
Run with: pytest
"""

import pytest
from redditbot.bot import contains_trigger


class TestContainsTrigger:
    def test_exact_match(self):
        assert contains_trigger("help me please", ["help me"]) is True

    def test_case_insensitive(self):
        assert contains_trigger("HELP ME please", ["help me"]) is True

    def test_partial_phrase_match(self):
        assert contains_trigger("I am confused about Python", ["confused about"]) is True

    def test_no_match(self):
        assert contains_trigger("everything is fine", ["help me", "anyone know"]) is False

    def test_empty_triggers(self):
        assert contains_trigger("help me", []) is False

    def test_multiple_triggers_one_matches(self):
        assert contains_trigger("how do I do this?", ["help me", "how do I", "anyone know"]) is True

    def test_empty_text(self):
        assert contains_trigger("", ["help me"]) is False
