"""Regression tests for the hosted configuration acknowledgement boundary."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from adclaw.config.storage import ConfigStorageConflict, ConfigStorageError
from adclaw.config.utils import load_config, save_config


class HostedConfigTests(TestCase):
    def test_invalid_remote_config_never_replaces_local_copy(self):
        with TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.json"
            config_path.write_bytes(b"{}")
            for content in (b"{", b"[]", b'{"channels":[]}'):
                with self.subTest(content=content):
                    storage = Mock()
                    storage.read.return_value = (content, '"old-etag"')
                    with patch(
                        "adclaw.config.utils.hosted_config_storage",
                        return_value=storage,
                    ):
                        with self.assertRaises(ConfigStorageError):
                            load_config(config_path)
                    self.assertEqual(config_path.read_bytes(), b"{}")
                    storage.write.assert_not_called()

    def test_stale_write_never_updates_local_copy_or_revision(self):
        with TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.json"
            storage = Mock()
            storage.read.return_value = (b"{}", '"old-etag"')
            storage.write.side_effect = ConfigStorageConflict("Stale config")
            with patch(
                "adclaw.config.utils.hosted_config_storage",
                return_value=storage,
            ):
                config = load_config(config_path)
                config.show_tool_details = True
                with self.assertRaises(ConfigStorageConflict):
                    save_config(config, config_path)
            self.assertEqual(config._storage_revision, '"old-etag"')
            self.assertEqual(config_path.read_bytes(), b"{}")
            self.assertEqual(storage.write.call_args.args[1], '"old-etag"')
