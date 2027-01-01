# -*- coding: utf-8 -*-
"""iMessage is only offered on macOS."""
import sys

import pytest

from adclaw.app.channels import registry
from adclaw.app.channels.manager import ChannelManager
from adclaw.app.routers import config as config_router
from adclaw.config.config import Config
from adclaw.config.utils import get_available_channels


@pytest.fixture(autouse=True)
def _no_enabled_filter(monkeypatch):
    monkeypatch.delenv("ADCLAW_ENABLED_CHANNELS", raising=False)


async def test_linux_hides_imessage(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert "imessage" not in registry.get_channel_registry()
    assert "imessage" not in get_available_channels()
    assert "qq" in registry.get_channel_registry()

    monkeypatch.setattr(config_router, "load_config", lambda: Config())
    assert "imessage" not in config_router.list_channels()
    assert "imessage" not in await config_router.list_channel_types()
    assert "qq" in config_router.list_channels()


def test_linux_existing_imessage_config_is_skipped(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    cfg = Config()
    cfg.channels.imessage.enabled = True
    mgr = ChannelManager.from_config(lambda *a, **k: None, cfg)
    assert all(c.channel != "imessage" for c in mgr.channels)
    assert cfg.channels.imessage.enabled is True


async def test_darwin_has_imessage(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert "imessage" in registry.get_channel_registry()
    assert "imessage" in get_available_channels()

    monkeypatch.setattr(config_router, "load_config", lambda: Config())
    assert "imessage" in config_router.list_channels()
    assert "imessage" in await config_router.list_channel_types()
