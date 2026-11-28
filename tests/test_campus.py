import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pilot_search.query.campus import CAMPUS_BASE_URL, CAMPUS_MODEL, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL, campus_settings
from pilot_search.query.completion import JsonCompletion, thinking_mode


class CampusSettingsTests(unittest.TestCase):
    def test_local_config_enables_campus_default_without_env_key(self):
        with tempfile.TemporaryDirectory() as temp:
            local = Path(temp) / "campus-api.local.json"
            local.write_text('{"api_key":"fixture-secret"}', encoding="utf-8")
            with (
                patch.dict(os.environ, {
                    "PILOT_SEARCH_API_KEY": "", "PILOT_SEARCH_CAMPUS_CONFIG": "",
                    "PILOT_SEARCH_API_BASE_URL": "https://unused.invalid",
                }),
                patch("pilot_search.query.campus.PROJECT", local.parent),
            ):
                settings = campus_settings()
                self.assertEqual(settings.base_url, CAMPUS_BASE_URL)
                self.assertEqual(settings.model, CAMPUS_MODEL)
                self.assertNotIn("fixture-secret", repr(settings))
                self.assertEqual(JsonCompletion.from_environment().endpoint, CAMPUS_BASE_URL + "/chat/completions")

    def test_explicit_env_key_can_target_a_different_endpoint(self):
        with patch.dict(os.environ, {
            "PILOT_SEARCH_API_KEY": "test",
            "PILOT_SEARCH_API_BASE_URL": "https://example.invalid/v1",
            "PILOT_SEARCH_CHAT_MODEL": "test-model",
        }, clear=True):
            settings = campus_settings()
            self.assertEqual(settings.base_url, "https://example.invalid/v1")
            self.assertEqual(settings.model, "test-model")

    def test_official_deepseek_thinking_is_scoped_to_each_request(self):
        client = JsonCompletion(api_key="fixture", base_url=DEEPSEEK_BASE_URL, model=DEEPSEEK_MODEL)
        result = b'{"choices":[{"message":{"content":"{}"}}]}'
        with patch("pilot_search.query.completion.urlopen", side_effect=lambda *a, **kw: io.BytesIO(result)) as remote:
            client("schema", {})
            with thinking_mode(True):
                client("schema", {})
            client("schema", {})
        regular, thinking, again = [json.loads(call.args[0].data) for call in remote.call_args_list]
        self.assertEqual(regular, again)
        self.assertEqual(regular["thinking"], {"type": "disabled"})
        self.assertNotIn("reasoning_effort", regular)
        self.assertEqual(thinking["thinking"], {"type": "enabled"})
        self.assertEqual(thinking["reasoning_effort"], "high")

    def test_submission_config_can_select_the_official_provider(self):
        with tempfile.TemporaryDirectory() as temp:
            local = Path(temp) / "campus-api.local.json"
            local.write_text(json.dumps({"api_key": "fixture", "base_url": DEEPSEEK_BASE_URL}), encoding="utf-8")
            with patch.dict(os.environ, {"PILOT_SEARCH_API_KEY": "", "PILOT_SEARCH_CAMPUS_CONFIG": str(local)}):
                settings = campus_settings()
                self.assertEqual((settings.base_url, settings.model), (DEEPSEEK_BASE_URL, DEEPSEEK_MODEL))
