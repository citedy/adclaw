"""Hosted disk checkpoints preserve files, secrets, and committed SQLite WAL."""
import hashlib
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from adclaw.hosted.workspace import Workspace, WorkspaceUnavailable


class MemoryWorkspace(Workspace):
    def __init__(self, root, backend):
        root.mkdir()
        self.working = root / "working"
        self.secret = root / "working.secret"
        super().__init__("http://127.0.0.1", "a" * 64, self.working, self.secret)
        self.backend = backend

    def _request(self, resource, limit, data=None, etag=None):
        if resource != "head":
            if data is not None:
                self.backend["chunks"][resource] = data
                return b"", ""
            return self.backend["chunks"][resource], ""
        revision = '"%032x"' % self.backend["revision"]
        if data is None:
            return json.dumps({"files": self.backend["files"]}).encode(), revision
        if self.backend.get("reject"):
            raise WorkspaceUnavailable("test write failure")
        if etag != revision:
            raise AssertionError("wrong predecessor")
        self.backend["revision"] += 1
        self.backend["files"] = json.loads(data)
        if self.backend.get("discard_ack"):
            raise WorkspaceUnavailable("test missing HTTP response")
        return b"", '"%032x"' % self.backend["revision"]


class DurableWorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.backend = {"revision": 1, "files": None, "chunks": {}}
        self.live = MemoryWorkspace(self.root / "live", self.backend)
        self.live.working.mkdir()
        self.live.secret.mkdir()
        (self.live.working / "config.json").write_text('{"ready":true}')

    def test_file_that_vanishes_before_upload_is_skipped(self):
        gone = self.live.working / "gone.tmp"
        self.assertIsNone(self.live._store_file(gone, "working/gone.tmp"))
        self.live._inventory_paths = lambda: iter([(gone, "working/gone.tmp")])
        self.assertEqual(self.live._inventory(), [])

    def test_new_container_restores_chat_files_secrets_and_wal(self):
        working = self.live.working
        (working / "sessions").mkdir()
        (working / "sessions/session.json").write_text('{"messages":["saved"]}')
        (working / "document.txt").write_text("saved file")
        (self.live.secret / "providers.json").write_text('{"key":"sample"}')
        db = sqlite3.connect(working / "aom.db")
        self.addCleanup(db.close)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA wal_autocheckpoint=0")
        db.execute("CREATE TABLE test_data(id INTEGER PRIMARY KEY, data TEXT)")
        db.execute("INSERT INTO test_data(data) VALUES ('committed in WAL')")
        db.commit()
        self.assertGreater((working / "aom.db-wal").stat().st_size, 0)

        self.live.checkpoint(seed=True)
        replacement = MemoryWorkspace(self.root / "replacement", self.backend)
        replacement.hydrate()

        self.assertEqual((replacement.working / "document.txt").read_text(), "saved file")
        self.assertEqual(
            json.loads((replacement.working / "sessions/session.json").read_text()),
            {"messages": ["saved"]},
        )
        self.assertEqual(
            (replacement.secret / "providers.json").read_text(), '{"key":"sample"}',
        )
        self.assertEqual((replacement.secret / "providers.json").stat().st_mode & 0o777, 0o600)
        self.assertFalse((replacement.working / "aom.db-wal").exists())
        with sqlite3.connect(replacement.working / "aom.db") as restored:
            self.assertEqual(restored.execute("SELECT data FROM test_data").fetchone(), ("committed in WAL",))

    def test_rejected_commit_and_corrupt_blob_preserve_previous_state(self):
        self.live.checkpoint(seed=True)
        config = self.live.working / "config.json"
        config.write_text('{"ready":false}')
        self.backend["reject"] = True
        with self.assertRaises(WorkspaceUnavailable):
            self.live.checkpoint()
        replacement = MemoryWorkspace(self.root / "replacement", self.backend)
        replacement.hydrate()
        previous = replacement.working / "config.json"
        self.assertEqual(previous.read_text(), '{"ready":true}')
        digest = hashlib.sha256(previous.read_bytes()).hexdigest()
        self.backend["chunks"]["blobs/" + digest] = b'{"ready":xxxx}'
        with self.assertRaises(WorkspaceUnavailable):
            replacement.hydrate()
        self.assertEqual(previous.read_text(), '{"ready":true}')

    def test_cas_response_loss_requires_exact_inventory_readback(self):
        self.live.checkpoint(seed=True)
        self.backend["discard_ack"] = True
        (self.live.working / "file.txt").write_text("ack lost")
        self.live.checkpoint()
        replacement = MemoryWorkspace(self.root / "replacement", self.backend)
        replacement.hydrate()
        self.assertEqual((replacement.working / "file.txt").read_text(), "ack lost")

    def test_unseeded_or_empty_workspace_fails_closed(self):
        with self.assertRaises(WorkspaceUnavailable):
            self.live.hydrate()
        with self.assertRaises(WorkspaceUnavailable):
            self.live.checkpoint()
        self.live.checkpoint(seed=True)
        (self.live.working / "config.json").unlink()
        with self.assertRaises(WorkspaceUnavailable):
            self.live.checkpoint()
        self.assertEqual(self.backend["files"][0]["path"], "working/config.json")


if __name__ == "__main__":
    unittest.main()


class SharedWorkspaceTests(unittest.TestCase):
    def test_concurrent_commits_do_not_fence_each_other(self):
        import threading
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        backend = {"revision": 1, "files": None, "chunks": {}}
        live = MemoryWorkspace(Path(temp.name) / "live", backend)
        live.working.mkdir()
        live.secret.mkdir()
        (live.working / "config.json").write_text('{"ready":true}')
        live.checkpoint(seed=True)
        errors = []

        def write(index):
            try:
                (live.working / f"note-{index}.txt").write_text(str(index))
                live.checkpoint()
            except Exception as error:  # pragma: no cover - asserted below
                errors.append(error)

        threads = [threading.Thread(target=write, args=(i,)) for i in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        names = {file["path"] for file in backend["files"]}
        self.assertTrue({f"working/note-{i}.txt" for i in range(6)} <= names, names)


class PeriodicCheckpointTests(unittest.TestCase):
    def test_background_write_is_checkpointed_and_failures_do_not_poison(self):
        import asyncio
        from unittest import mock
        import adclaw.hosted.commit as commit
        from adclaw.hosted.workspace import WorkspaceFenced

        calls = []

        class Fake:
            def checkpoint(self):
                calls.append("ok")
                if len(calls) == 1:
                    raise WorkspaceUnavailable("storage blip")
                if len(calls) == 3:
                    raise WorkspaceFenced("replaced")

        commit._checkpoint_failed.clear()
        self.addCleanup(commit._checkpoint_failed.clear)

        async def run():
            with mock.patch.object(commit, "hosted_workspace", return_value=Fake()):
                task = asyncio.create_task(commit.checkpoint_periodically(0.01))
                while len(calls) < 3:
                    await asyncio.sleep(0.01)
                    if len(calls) == 2:
                        self.assertTrue(commit.workspace_ready(), "a blip must not poison")
                await asyncio.sleep(0.05)
                task.cancel()

        asyncio.run(run())
        self.assertFalse(commit.workspace_ready(), "a fenced workspace must poison")
        self.assertEqual(len(calls), 3, "no checkpoints after poisoning")
