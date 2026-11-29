import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import start


class LauncherTests(unittest.TestCase):
    def test_launcher_wins_over_external_scripts_package(self):
        with TemporaryDirectory() as directory:
            external = Path(directory) / "scripts"
            external.mkdir()
            (external / "__init__.py").write_text(
                "raise RuntimeError('external scripts package was imported')", encoding="utf-8",
            )
            env = dict(os.environ, PYTHONPATH=directory)
            result = subprocess.run(
                [sys.executable, "-B", "-m", "scripts.start", "--help"],
                cwd=start.ROOT, env=env, capture_output=True, text=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--setup-only", result.stdout)

    def test_uses_native_wheel_platforms(self):
        self.assertTrue(start.supported_platform("Windows", "AMD64"))
        self.assertTrue(start.supported_platform("Darwin", "arm64"))
        self.assertTrue(start.supported_platform("Linux", "aarch64"))
        self.assertTrue(start.supported_platform("Linux", "x86_64"))
        self.assertFalse(start.supported_platform("Darwin", "x86_64"))

    def test_runtime_reuses_model_folder_and_respects_overrides(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = root / "models" / "graph/pilot-2080/graph.json"
            snapshot.parent.mkdir(parents=True)
            snapshot.touch()
            defaults = start.runtime_environment(root, {}, system="Darwin")
            self.assertEqual(Path(defaults["PILOT_SEARCH_DATA"]), Path.home() / "Library/Application Support/Pilot3")
            env = start.runtime_environment(root, {
                "PILOT_SEARCH_MODELS": "models",
                "PILOT_SEARCH_DATA": "state",
                "PILOT_SEARCH_GRAPH_VECTORS": "custom.json",
            }, system="Linux")
            self.assertEqual(env["PILOT_SEARCH_GRAPH_SNAPSHOT"], str(snapshot))
            self.assertEqual(env["PILOT_SEARCH_GRAPH_VECTORS"], "custom.json")
            self.assertEqual(env["PILOT_SEARCH_GRAPHITI_EMBEDDER"], str(root / "models/encoder"))
            self.assertEqual(env["PILOT_SEARCH_GRAPHITI_DATABASE"], str(root / "state/memory.relate"))

    def test_downloads_missing_encoder_and_optional_bart_only(self):
        with TemporaryDirectory() as directory:
            models = Path(directory)
            self.assertEqual(start.models_to_download(models, with_bart=False), ("encoder",))
            self.assertEqual(start.models_to_download(models, with_bart=True), ("encoder", "bart"))
            (models / "encoder").mkdir()
            for name in ("config.json", "tokenizer.json", "model.safetensors"):
                (models / "encoder" / name).touch()
            self.assertEqual(start.models_to_download(models, with_bart=False), ())
            self.assertEqual(start.models_to_download(models, with_bart=True), ("bart",))

    def test_reuses_pinned_offline_environment(self):
        installed = {name.replace("-", "_"): version for name, version in start.dependencies(start.ROOT).items()}
        installed["torch"] += "+cpu"
        with patch.object(start.subprocess, "check_output", return_value=json.dumps(installed).encode()), \
             patch.object(start.subprocess, "run") as run:
            start.install_dependencies("python", root=start.ROOT, system="Windows")
        run.assert_not_called()

    def test_fresh_linux_install_gets_cpu_torch_before_requirements(self):
        with patch.object(start.subprocess, "check_output", return_value=b"{}"), \
             patch.object(start.subprocess, "run") as run:
            start.install_dependencies("python", root=start.ROOT, system="Linux")
        commands = [call.args[0] for call in run.call_args_list]
        self.assertIn(start.CPU_TORCH_INDEX, commands[0])
        self.assertIn(f"torch=={start.dependencies(start.ROOT)['torch']}+cpu", commands[0])
        self.assertIn("requirements-desktop.txt", commands[1])
        self.assertEqual(commands[-1][-1], "check")
