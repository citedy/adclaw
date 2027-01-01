# -*- coding: utf-8 -*-
"""Every chat channel answers only the people and groups its owner allowed."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

pytest.importorskip("telegram")

from adclaw.app.channels.telegram.channel import TelegramChannel  # noqa: E402
from adclaw.app.channels import manager  # noqa: E402
from adclaw.config.config import Config, TelegramConfig  # noqa: E402

TOKEN = "123456:abcdefghijklmnopqrstuvwxyz012345678"


def _channel(allowed):
    config = TelegramConfig(enabled=True, bot_token=TOKEN, allowed_chats=allowed)
    channel = TelegramChannel.from_config(None, config).clone(config)
    channel.received = []
    channel._enqueue = channel.received.append
    channel._handle_menu_command = AsyncMock()
    channel._switch_model = AsyncMock(return_value=True)
    channel._force_clear_session = AsyncMock()
    return channel


def _handlers(channel):
    callback, message = channel._application.handlers[0]
    return message.callback, callback.callback


def _say(channel, chat_id, user_id, text="hi", chat_type="private"):
    bot = SimpleNamespace(send_message=AsyncMock())
    message = SimpleNamespace(
        text=text, caption=None, entities=[], caption_entities=[], photo=None,
        document=None, video=None, voice=None, audio=None, message_id=1,
        chat=SimpleNamespace(id=chat_id, type=chat_type),
        from_user=SimpleNamespace(id=user_id, username="u"),
    )
    update = SimpleNamespace(message=message, edited_message=None)
    asyncio.run(_handlers(channel)[0](update, SimpleNamespace(bot=bot)))
    return bot.send_message


def _press(channel, chat_id, user_id, data):
    query = SimpleNamespace(
        data=data, answer=AsyncMock(), edit_message_text=AsyncMock(),
        message=SimpleNamespace(chat=SimpleNamespace(id=chat_id), delete=AsyncMock()),
        from_user=SimpleNamespace(id=user_id, username="u"),
    )
    asyncio.run(
        _handlers(channel)[1](SimpleNamespace(callback_query=query), SimpleNamespace(bot=None)),
    )


def test_nobody_is_allowed_by_default():
    channel = _channel([])
    sent = _say(channel, 42, 42)
    assert channel.received == []
    text = sent.await_args.kwargs["text"]
    assert "42" in text and "Allowed chats" in text
    _say(channel, 42, 42, "/status").assert_not_awaited()
    channel._handle_menu_command.assert_not_awaited()


@pytest.mark.parametrize("allowed", [["42"], [42], [" 42 "]])
def test_the_owner_is_answered(allowed):
    channel = _channel(allowed)
    _say(channel, 42, 42).assert_not_awaited()
    assert len(channel.received) == 1
    _say(channel, 43, 43)
    assert len(channel.received) == 1


def test_groups():
    channel = _channel(["-100", "42"])
    _say(channel, -100, 7, chat_type="supergroup")
    _say(channel, -200, 42, chat_type="supergroup")
    assert len(channel.received) == 2
    _say(channel, -200, 7, chat_type="supergroup").assert_not_awaited()
    assert len(channel.received) == 2


def test_buttons_need_permission_too():
    channel = _channel(["42"])
    for data in ("model::p::m", "persona::x", "confirm_new::yes", "/clear", "/new"):
        _press(channel, 43, 43, data)
    channel._switch_model.assert_not_awaited()
    channel._force_clear_session.assert_not_awaited()
    assert (channel.received, channel._chat_persona) == ([], {})
    _press(channel, 42, 42, "model::p::m")
    channel._switch_model.assert_awaited_once_with("p", "m")


def test_a_new_channel_answers_nobody():
    """Forgetting to pass the list must close the channel, not open it."""
    channel = TelegramChannel.from_config(None, TelegramConfig(allowed_chats=["42"]))
    assert channel.refusal("42", private=False) == ""


def test_manager_sets_the_list(monkeypatch):
    registry = {"telegram": TelegramChannel}
    monkeypatch.setattr(manager, "get_available_channels", lambda: list(registry))
    monkeypatch.setattr(manager, "get_channel_registry", lambda: registry)
    config = Config()
    config.channels.telegram = TelegramConfig(allowed_chats=["42", 7])
    (channel,) = manager.ChannelManager.from_config(None, config).channels
    assert channel.refusal("42", private=True) is None
    assert channel.refusal("7", private=True) is None
    assert channel.refusal("8", private=True)

    monkeypatch.setenv("TELEGRAM_ALLOWED_CHATS", "42, -100,")
    (channel,) = manager.ChannelManager.from_env(None).channels
    assert channel._allowed_chats == {"42", "-100"}


def test_discord(monkeypatch):
    pytest.importorskip("discord")
    from adclaw.app.channels.discord_.channel import DiscordChannel
    from adclaw.config.config import DiscordConfig

    config = DiscordConfig(enabled=True, bot_token="t", allowed_chats=["1", "500"])
    channel = DiscordChannel.from_config(None, config).clone(config)
    received = []
    channel._enqueue = received.append

    def say(author, channel_id, guild=None):
        place = SimpleNamespace(id=channel_id, send=AsyncMock())
        message = SimpleNamespace(
            author=SimpleNamespace(id=author, bot=False), content="hi", attachments=[],
            channel=place, guild=guild and SimpleNamespace(id=guild), id=9,
        )
        asyncio.run(channel._client.on_message(message))
        return place.send

    say(1, 10).assert_not_awaited()
    say(2, 500, guild=3)
    assert len(received) == 2
    assert "2" in say(2, 11).await_args.args[0]
    say(2, 11).assert_not_awaited()
    say(2, 12, guild=3).assert_not_awaited()
    assert len(received) == 2


def test_dingtalk():
    pytest.importorskip("dingtalk_stream")
    from adclaw.app.channels.dingtalk.channel import DingTalkChannel
    from adclaw.app.channels.dingtalk.handler import DingTalkChannelHandler
    from adclaw.config.config import DingTalkConfig

    config = DingTalkConfig(enabled=True, client_id="c", client_secret="s", allowed_chats=["staff1"])
    channel = DingTalkChannel.from_config(None, config).clone(config)

    async def say(staff, kind="1"):
        received = []

        def answer(native):
            received.append(native)
            native["meta"]["reply_future"].set_result("done")

        handler = DingTalkChannelHandler(
            asyncio.get_running_loop(), answer, "", None, refusal=channel.refusal,
        )
        handler.reply_text = Mock()
        data = {
            "msgtype": "text", "text": {"content": "hi"}, "senderStaffId": staff,
            "senderId": f"id-{staff}", "senderNick": "n", "conversationId": "c1",
            "conversationType": kind, "msgId": "m",
        }
        await handler.process(SimpleNamespace(data=data, headers=SimpleNamespace(message_id="m")))
        call = handler.reply_text.call_args
        return received, call and call.args[0]

    assert len(asyncio.run(say("staff1"))[0]) == 1
    received, reply = asyncio.run(say("staff2"))
    assert received == [] and "staff2" in reply
    assert asyncio.run(say("staff3", kind="2")) == ([], None)


def test_feishu():
    pytest.importorskip("lark_oapi")
    from adclaw.app.channels.feishu.channel import FeishuChannel
    from adclaw.config.config import FeishuConfig

    config = FeishuConfig(enabled=True, app_id="a", app_secret="s", allowed_chats=["ou_1", "oc_1"])
    channel = FeishuChannel.from_config(None, config).clone(config)
    received = []
    channel._enqueue = received.append
    channel._send_text = AsyncMock()
    channel._add_reaction = AsyncMock()
    channel._get_user_name_by_open_id = AsyncMock(return_value="n")

    def say(sender, chat, kind, number=iter(range(99))):
        message = SimpleNamespace(
            message_id=f"m{next(number)}", chat_id=chat, chat_type=kind,
            message_type="text", content='{"text": "hi"}', mentions=None,
        )
        person = SimpleNamespace(sender_id=SimpleNamespace(open_id=sender), sender_type="user", name="n")
        asyncio.run(channel._on_message(SimpleNamespace(event=SimpleNamespace(message=message, sender=person))))

    say("ou_1", "oc_9", "p2p")
    say("ou_2", "oc_1", "group")
    assert len(received) == 2
    say("ou_2", "oc_8", "group")
    channel._send_text.assert_not_awaited()
    say("ou_2", "oc_9", "p2p")
    assert channel._send_text.await_args.args[:2] == ("open_id", "ou_2")
    assert len(received) == 2


def test_qq():
    from adclaw.app.channels.qq.channel import QQChannel
    from adclaw.config.config import QQConfig

    config = QQConfig(enabled=True, app_id="a", client_secret="s", allowed_chats=["me", "g1"])
    channel = QQChannel.from_config(None, config).clone(config)
    channel.send = AsyncMock()

    async def scenario():
        channel._loop = asyncio.get_running_loop()
        assert channel._admit("me", {"message_type": "c2c"})
        assert channel._admit("x", {"message_type": "group", "group_openid": "g1"})
        assert not channel._admit("x", {"message_type": "group", "group_openid": "g2"})
        assert not channel._admit("x", {"message_type": "c2c"})
        await asyncio.sleep(0.05)

    asyncio.run(scenario())
    channel.send.assert_awaited_once()
    assert "x" in channel.send.await_args.args[1]


def test_every_ingress_is_checked():
    """A new way in must ask refusal() before it reaches the agent."""
    root = Path(manager.__file__).parent
    for name in ("telegram", "discord_", "feishu", "qq", "imessage"):
        source = (root / name / "channel.py").read_text(encoding="utf-8")
        assert "self.refusal(" in source, name
    qq = (root / "qq" / "channel.py").read_text(encoding="utf-8")
    assert qq.count("self._enqueue(request)") == qq.count("if not self._admit(sender, meta):") == 4
