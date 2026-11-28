import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pilot_search.query.campus import CAMPUS_BASE_URL, CAMPUS_MODEL, campus_settings
from pilot_search.query.completion import JsonCompletion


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
