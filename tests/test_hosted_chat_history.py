"""A hosted direct-chat session without a native session file still lists its turns."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest import mock


class HostedChatHistoryTests(unittest.TestCase):
    def test_journal_only_session_returns_history(self):
        from adclaw.app.runner import api

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        spec = SimpleNamespace(session_id="s1", user_id="default")

        class Manager:
            async def get_chat(self, _chat_id):
                return spec

        session = SimpleNamespace(
            _get_save_path=lambda _sid, _uid: str(Path(temp.name) / "missing.json"),
        )
        journal = [SimpleNamespace(role="user"), SimpleNamespace(role="assistant")]
        with mock.patch.object(api, "hosted_history", return_value=journal) as history, \
                mock.patch.object(api, "ChatHistory", side_effect=lambda messages: messages):
            messages = asyncio.run(api.get_chat("c1", Manager(), session))
        history.assert_called_once_with("s1", "default")
        self.assertEqual(messages, journal)


if __name__ == "__main__":
    unittest.main()


class HostedCheckpointRouteTests(unittest.TestCase):
    def test_checkpoint_route_commits_before_204_and_reports_storage_failure(self):
        import adclaw.hosted.commit as commit
        from adclaw.hosted.workspace import WorkspaceUnavailable
        from fastapi import FastAPI, Response
        from fastapi.testclient import TestClient

        app = FastAPI()

        @app.post("/api/hosted/checkpoint", status_code=204)
        def hosted_checkpoint():
            return Response(status_code=204)

        app.add_middleware(commit.HostedWorkspaceCommitMiddleware)
        calls = []

        class Fake:
            fail = False

            def checkpoint(self):
                calls.append("checkpoint")
                if self.fail:
                    raise WorkspaceUnavailable("storage down")

        fake = Fake()
        commit._checkpoint_failed.clear()
        self.addCleanup(commit._checkpoint_failed.clear)
        with mock.patch.object(commit, "hosted_workspace", return_value=fake):
            client = TestClient(app)
            self.assertEqual(client.post("/api/hosted/checkpoint").status_code, 204)
            self.assertEqual(calls, ["checkpoint"])
            fake.fail = True
            self.assertEqual(client.post("/api/hosted/checkpoint").status_code, 503)

    def _run_commit(self, errors):
        import adclaw.hosted.commit as commit

        calls = []

        class Fake:
            def checkpoint(self):
                calls.append("checkpoint")
                if len(calls) <= len(errors):
                    raise errors[len(calls) - 1]

        commit._checkpoint_failed.clear()
        self.addCleanup(commit._checkpoint_failed.clear)
        with mock.patch.object(commit, "hosted_workspace", return_value=Fake()), \
                mock.patch.object(commit, "COMMIT_RETRY_DELAYS", (0, 0, None)):
            try:
                asyncio.run(commit.commit_workspace())
            except Exception as error:
                return calls, error
        return calls, None

    def test_transient_checkpoint_failure_is_retried_without_poisoning(self):
        import adclaw.hosted.commit as commit
        from adclaw.hosted.workspace import WorkspaceUnavailable

        calls, error = self._run_commit([WorkspaceUnavailable("blip")])
        self.assertIsNone(error)
        self.assertTrue(commit.workspace_ready())
        self.assertEqual(len(calls), 2)

    def test_fenced_checkpoint_poisons_immediately(self):
        import adclaw.hosted.commit as commit
        from adclaw.hosted.workspace import WorkspaceFenced

        calls, error = self._run_commit([WorkspaceFenced("replaced")])
        self.assertIsInstance(error, WorkspaceFenced)
        self.assertFalse(commit.workspace_ready())
        self.assertEqual(len(calls), 1)
