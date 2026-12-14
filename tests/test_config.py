"""Tests for settings helpers: credentials check and Web UI branding."""

import pytest

from redditbot import config
from redditbot.config import BRAND_DEFAULTS, branding


class TestMissingCredentials:
    def test_lists_unset(self, monkeypatch):
        for name in ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USERNAME", "REDDIT_PASSWORD"):
            monkeypatch.setattr(config, name, "x")
        monkeypatch.setattr(config, "REDDIT_CLIENT_SECRET", "")
        assert config.missing_credentials() == ["REDDIT_CLIENT_SECRET"]


class TestBranding:
    def test_defaults_when_unset(self):
        assert branding({}) == BRAND_DEFAULTS

    def test_custom_values(self):
        env = {
            "BRAND_NAME": "HelperBot",
            "BRAND_TAGLINE": "Helping r/learnpython since 2026",
            "BRAND_ICON": "🦉",
            "BRAND_LOGO_URL": "https://example.com/logo.png",
            "BRAND_ACCENT_COLOR": "#1E90FF",
        }
        assert branding(env) == {
            "name": "HelperBot",
            "tagline": "Helping r/learnpython since 2026",
            "icon": "🦉",
            "logo_url": "https://example.com/logo.png",
            "accent_color": "#1E90FF",
        }

    def test_values_are_trimmed(self):
        assert branding({"BRAND_NAME": "  HelperBot  "})["name"] == "HelperBot"

    @pytest.mark.parametrize("var", ["BRAND_NAME", "BRAND_TAGLINE", "BRAND_ACCENT_COLOR", "BRAND_LOGO_URL"])
    def test_blank_uses_default(self, var):
        assert branding({var: "   "}) == BRAND_DEFAULTS

    def test_empty_icon_hides_it(self):
        assert branding({"BRAND_ICON": ""})["icon"] == ""

    @pytest.mark.parametrize("color", ["#abc", "#A1B2C3"])
    def test_valid_colors(self, color):
        assert branding({"BRAND_ACCENT_COLOR": color})["accent_color"] == color

    @pytest.mark.parametrize("color", [
        "red", "#12345", "#1234567", "ff4500", "#ggg",
        "#fff; } body { display:none", "#fff</style><script>alert(1)</script>",
    ])
    def test_invalid_color_falls_back(self, color, caplog):
        assert branding({"BRAND_ACCENT_COLOR": color})["accent_color"] == "#ff4500"
        assert "BRAND_ACCENT_COLOR" in caplog.text

    @pytest.mark.parametrize("url", [
        "javascript:alert(1)", "data:image/png;base64,xx", "ftp://example.com/a.png",
        "example.com/logo.png", "https://exa mple.com/logo.png",
    ])
    def test_invalid_logo_url_ignored(self, url, caplog):
        assert branding({"BRAND_LOGO_URL": url})["logo_url"] == ""
        assert "BRAND_LOGO_URL" in caplog.text

    @pytest.mark.parametrize("var, limit", [
        ("BRAND_NAME", 60), ("BRAND_TAGLINE", 200), ("BRAND_ICON", 16),
    ])
    def test_too_long_falls_back(self, var, limit, caplog):
        key = var.removeprefix("BRAND_").lower()
        assert branding({var: "x" * limit})[key] == "x" * limit
        assert branding({var: "x" * (limit + 1)})[key] == BRAND_DEFAULTS[key]
        assert var in caplog.text
