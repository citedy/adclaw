"""An empty console session id gets the channel default instead of a 422."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest import mock


class HostedAgentProcessTests(unittest.TestCase):
    def test_empty_session_id_defaults_to_channel_and_user(self):
        import adclaw.app._app as _app

        async def stream(_request, _turn):
            return
            yield

        begin_turn = mock.AsyncMock(return_value=None)
        chat_manager = SimpleNamespace(get_or_create_chat=mock.AsyncMock())
        request = {
            "input": [{"role": "user", "content": [{"type": "text", "text": "who are you?"}]}],
            "session_id": "",
            "user_id": "default",
            "channel": "console",
            "id": "r1",
        }
        with mock.patch.object(_app, "hosted_workspace", return_value=object()), \
                mock.patch.object(_app, "_host_ai_direct_chat_enabled", return_value=True), \
                mock.patch.object(_app, "begin_turn", begin_turn), \
                mock.patch.object(_app.app.state, "chat_manager", chat_manager, create=True), \
                mock.patch.object(_app, "_agent_process_sse_generator", stream):
            asyncio.run(_app.adclaw_agent_process(request))
        self.assertEqual(begin_turn.await_args.args, ("r1", "console:default", "default", "who are you?"))
        self.assertEqual(chat_manager.get_or_create_chat.await_args.kwargs["session_id"], "console:default")


    def test_agent_loop_gets_the_same_session_default(self):
        import adclaw.app._app as _app

        seen = {}

        def stream(request, turn):
            seen["request"], seen["turn"] = request, turn

            async def empty():
                return
                yield

            return empty()

        request = {
            "input": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
            "session_id": "",
            "user_id": "default",
            "channel": "console",
            "id": "r2",
        }
        with mock.patch.object(_app, "hosted_workspace", return_value=object()), \
                mock.patch.object(_app, "_host_ai_direct_chat_active", return_value=False), \
                mock.patch.object(_app, "_agent_process_sse_generator", stream):
            asyncio.run(_app.adclaw_agent_process(request))
        self.assertEqual(seen["request"]["session_id"], "console:default")
        self.assertIsNone(seen["turn"])
