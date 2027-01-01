import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from adclaw.providers import store

MODEL = "@cf/meta/llama-3.1-8b-instruct-fp8-fast"


def _provider_env(base_url: str = "https://real.adclaw.app/api/host-ai/v1"):
    return {
        "id": "adclaw-host-ai",
        "name": "AdClaw AI",
        "base_url": base_url,
        "default_base_url": base_url,
        "api_key": "ach_test",
        "models": [{"id": MODEL, "name": "Fast default"}],
    }


class ManagedHostAiProviderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "providers.json"
        self.path.write_text(
            json.dumps({"providers": {}, "custom_providers": {}}),
            encoding="utf-8",
        )

    def test_delete_is_blocked(self):
        with self.assertRaises(ValueError) as ctx:
            store.delete_custom_provider("adclaw-host-ai")
        self.assertIn("cannot be removed", str(ctx.exception))

    def test_restores_provider_and_active_model(self):
        env = {
            "ADCLAW_HOST_AI_PROVIDER": json.dumps(_provider_env()),
            "ADCLAW_HOST_AI_DEFAULT_MODEL": MODEL,
        }
        with mock.patch.dict(os.environ, env), mock.patch.object(
            store,
            "sync_custom_providers",
        ):
            data = store.load_providers_json(self.path)
        self.assertIn("adclaw-host-ai", data.custom_providers)
        self.assertEqual(data.active_llm.provider_id, "adclaw-host-ai")
        self.assertEqual(data.active_llm.model, MODEL)
        on_disk = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIn("adclaw-host-ai", on_disk["custom_providers"])

    def test_invalid_base_url_is_ignored(self):
        env = {
            "ADCLAW_HOST_AI_PROVIDER": json.dumps(
                _provider_env("https://evil.example.com/api/host-ai/v1"),
            ),
            "ADCLAW_HOST_AI_DEFAULT_MODEL": MODEL,
        }
        with mock.patch.dict(os.environ, env), mock.patch.object(
            store,
            "sync_custom_providers",
        ):
            data = store.load_providers_json(self.path)
        self.assertNotIn("adclaw-host-ai", data.custom_providers)
        self.assertEqual(data.active_llm.provider_id, "")


if __name__ == "__main__":
    unittest.main()
