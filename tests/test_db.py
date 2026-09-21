"""
Tests for database helper logic (pure unit tests — no real DB required).
Run with: pytest
"""

import pytest
from unittest.mock import patch, MagicMock
from redditbot import db


class TestLoadBotData:
    def test_raises_when_pool_not_init(self):
        """load_bot_data should raise if db.init() was never called."""
        original = db._pool
        db._pool = None
        with pytest.raises(RuntimeError, match="not initialised"):
            db.load_bot_data()
        db._pool = original


class TestValidateSeedDefaults:
    def test_defaults_have_required_keys(self):
        assert "subreddits" in db._DEFAULTS
        assert "trigger_words" in db._DEFAULTS
        assert "responses" in db._DEFAULTS

    def test_defaults_are_non_empty_lists(self):
        for key, val in db._DEFAULTS.items():
            assert isinstance(val, list), f"{key} should be a list"
            assert len(val) > 0, f"{key} should not be empty"
