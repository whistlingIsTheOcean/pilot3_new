"""Fetch only the files used by each pinned model and verify its checkpoint."""

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen


MANIFEST = Path(__file__).with_name("models.json")
MODEL_FILES = [
    "config.json", "tokenizer_config.json", "tokenizer.json", "special_tokens_map.json",
    "added_tokens.json", "generation_config.json", "vocab.txt", "vocab.json", "merges.txt",
    "sentencepiece.bpe.model",
]


def checkpoint_is_verified(directory: Path, specification: dict) -> bool:
    path = directory / specification["weight"]
    if not path.is_file() or path.stat().st_size != specification["weight_bytes"]:
        return False
    with path.open("rb") as checkpoint:
        digest = hashlib.file_digest(checkpoint, "sha256").hexdigest()
    return digest == specification["weight_sha256"]


def fetch_files(endpoint: str, destination: Path, specification: dict) -> None:
    repo = specification["repo"]
    revision = specification["revision"]
    with urlopen(f"{endpoint}/api/models/{repo}/revision/{revision}", timeout=15) as response:
        metadata = json.load(response)
    if metadata["sha"] != revision:
        raise ValueError("Model metadata returned a different revision")
    available = {row["rfilename"] for row in metadata["siblings"]}
    checkpoint = specification["weight"]
    destination.mkdir(parents=True, exist_ok=True)
    files = [filename for filename in MODEL_FILES if filename in available]
    if not checkpoint_is_verified(destination, specification):
        if checkpoint not in available:
            raise ValueError("Pinned checkpoint is absent from the model revision")
        files.append(checkpoint)
    for filename in files:
        path = destination / filename
        if filename != checkpoint and path.is_file() and path.stat().st_size:
            continue
        partial = path.with_suffix(path.suffix + ".partial")
        url = f"{endpoint}/{repo}/resolve/{revision}/{quote(filename)}"
        timeout = max(600, specification["weight_bytes"] // 2**20 + 120) if filename == checkpoint else 120
        command = [
            "curl", "--fail", "--silent", "--show-error", "--location", "--retry", "1",
            "--connect-timeout", "12", "--speed-time", "25", "--speed-limit", "65536",
            "--max-time", str(timeout), "--output", str(partial), url,
        ]
        if partial.is_file() and partial.stat().st_size:
            resumed = subprocess.run([*command, "--continue-at", "-"], check=False)
            if resumed.returncode == 33:
                subprocess.run(command, check=True)
            else:
                resumed.check_returncode()
        else:
            subprocess.run(command, check=True)
        partial.replace(path)


def main() -> int:
    models = json.loads(MANIFEST.read_text(encoding="utf-8"))["models"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--endpoint", default="https://huggingface.co")
    parser.add_argument("--models", nargs="+", choices=tuple(models), default=list(models))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    failures = []
    for label in args.models:
        specification = models[label]
        destination = args.output / label
        verified = checkpoint_is_verified(destination, specification)
        if not verified and shutil.disk_usage(args.output).free < specification["weight_bytes"] + 2**30:
            failures.append(label)
            print(f"{label}: insufficient local disk space", flush=True)
            continue
        print(f"{label}: {specification['revision']} via {args.endpoint}", flush=True)
        try:
            if not verified or any(not (destination / name).is_file()
                                   for name in ("config.json", "tokenizer_config.json", "tokenizer.json")):
                fetch_files(args.endpoint.rstrip("/"), destination, specification)
            if not checkpoint_is_verified(destination, specification):
                raise ValueError("checkpoint size or SHA-256 mismatch")
            print(f"{label}: verified SHA-256 {specification['weight_sha256']}", flush=True)
        except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
            failures.append(label)
            print(f"{label}: {type(error).__name__}: {error}", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
