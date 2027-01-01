"""Hosted direct chat sends earlier journal turns to the model."""
import asyncio
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock


def _request(text, request_id="r2"):
    return {
        "id": request_id,
        "session_id": "console:default",
        "user_id": "default",
        "input": [{"role": "user", "content": [{"type": "text", "text": text}]}],
    }


class HostedDirectChatMemoryTests(unittest.TestCase):
    def setUp(self):
        from adclaw.app.runner import hosted_turns

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.hosted_turns = hosted_turns
        patcher = mock.patch.object(hosted_turns, "WORKING_DIR", Path(temp.name) / "work")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _entry(self, request_id, created_at, text, answer):
        directory = self.hosted_turns._journal_directory("console:default", "default")
        directory.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(request_id.encode()).hexdigest() + ".json"
        (directory / name).write_text(
            json.dumps({"created_at": created_at, "input": text, "answer": answer}),
            encoding="utf-8",
        )

    def _sent(self, request):
        """Messages (without the system message) the model receives."""
        import adclaw.app._app as _app

        seen = {}

        async def stream(_cfg, messages, _timeout):
            seen["messages"] = messages
            yield "ok"

        def passthrough(_request, messages):
            return "system", messages, None

        async def run():
            events = _app._host_ai_direct_sse_events(
                request, mock.Mock(), 0, mock.Mock(replay=False, complete=mock.AsyncMock()),
            )
            async for _ in events:
                pass

        with mock.patch.object(_app, "_stream_host_ai_direct_completion", stream), \
                mock.patch.object(_app, "_host_ai_persona_context", passthrough):
            asyncio.run(run())
        return seen["messages"][1:]

    def test_second_turn_carries_first_turn_in_order(self):
        self._entry("r1", 1, "my name is Ann", "Nice to meet you, Ann")
        self._entry("r2", 2, "what is my name?", None)
        self.assertEqual(
            self._sent(_request("what is my name?")),
            [
                {"role": "user", "content": "my name is Ann"},
                {"role": "assistant", "content": "Nice to meet you, Ann"},
                {"role": "user", "content": "what is my name?"},
            ],
        )

    def test_unfinished_turn_is_not_sent(self):
        self._entry("r0", 1, "hello", "hi")
        self._entry("r1", 2, "lost message", None)
        self._entry("r2", 3, "again", None)
        sent = self._sent(_request("again"))
        self.assertEqual([m["content"] for m in sent], ["hello", "hi", "again"])

    def test_history_cap_keeps_newest_and_starts_with_user(self):
        for i in range(5):
            self._entry(f"p{i}", i, f"q{i}", f"a{i}")
        self._entry("r2", 10, "now", None)
        # Cap 4 keeps [a3, q4, a4, now]; the leading assistant message is dropped.
        with mock.patch.dict("os.environ", {"ADCLAW_HOST_AI_DIRECT_HISTORY_MESSAGES": "4"}):
            sent = self._sent(_request("now"))
        self.assertEqual([m["content"] for m in sent], ["q4", "a4", "now"])
        self.assertEqual(sent[0]["role"], "user")
        # Cap 5 lands exactly on a user message.
        with mock.patch.dict("os.environ", {"ADCLAW_HOST_AI_DIRECT_HISTORY_MESSAGES": "5"}):
            sent = self._sent(_request("now"))
        self.assertEqual([m["content"] for m in sent], ["q3", "a3", "q4", "a4", "now"])
        self.assertEqual(sent[0]["role"], "user")

    def test_empty_journal_sends_request_input(self):
        self._entry("r2", 1, "hello", None)
        self.assertEqual(self._sent(_request("hello")), [{"role": "user", "content": "hello"}])


if __name__ == "__main__":
    unittest.main()
