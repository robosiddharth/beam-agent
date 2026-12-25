"""Tests for gateway weak credential rejection at startup.

Ported from openclaw/openclaw#64586: rejects known-weak placeholder
tokens at gateway startup instead of letting them silently fail
against platform APIs.
"""

import logging

import pytest

from gateway.config import PlatformConfig, Platform, _validate_gateway_config


# ---------------------------------------------------------------------------
# Helper: create a minimal GatewayConfig with one enabled platform
# ---------------------------------------------------------------------------


def _make_gateway_config(platform, token, enabled=True, **extra_kwargs):
    """Create a minimal GatewayConfig-like object for validation testing."""
    from gateway.config import GatewayConfig

    config = GatewayConfig(platforms={})
    pconfig = PlatformConfig(enabled=enabled, token=token, **extra_kwargs)
    config.platforms[platform] = pconfig
    return config


def _validate_and_return(config):
    """Call _validate_gateway_config and return the config (mutated in place)."""
    _validate_gateway_config(config)
    return config


# ---------------------------------------------------------------------------
# Unit tests: platform token placeholder rejection
# ---------------------------------------------------------------------------


class TestPlatformTokenPlaceholderGuard:
    """Verify that _validate_gateway_config disables platforms with placeholder tokens."""

    def test_rejects_triple_asterisk(self, caplog):
        """'***' is the .env.example placeholder — should be rejected."""
        config = _make_gateway_config(Platform.TELEGRAM, "***")
        with caplog.at_level(logging.ERROR):
            _validate_and_return(config)
        assert config.platforms[Platform.TELEGRAM].enabled is False
        assert "placeholder" in caplog.text.lower()


    def test_accepts_real_token(self, caplog):
        """A real-looking bot token should pass validation."""
        config = _make_gateway_config(
            Platform.TELEGRAM, "7123456789:AAHdqTcvCH1vGWJxfSeOfSAs0K5PALDsaw"
        )
        with caplog.at_level(logging.ERROR):
            _validate_and_return(config)
        assert config.platforms[Platform.TELEGRAM].enabled is True
        assert "placeholder" not in caplog.text.lower()


    def test_disabled_platform_not_checked(self, caplog):
        """Disabled platforms should not be validated."""
        config = _make_gateway_config(Platform.TELEGRAM, "***", enabled=False)
        with caplog.at_level(logging.ERROR):
            _validate_and_return(config)
        assert "placeholder" not in caplog.text.lower()


# ---------------------------------------------------------------------------
# Integration test: API server placeholder key on network-accessible host
# ---------------------------------------------------------------------------

