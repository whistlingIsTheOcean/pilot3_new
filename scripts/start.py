"""Prepare a native Python environment and launch the integrated paper assistant."""

import argparse
import json
import os
import platform
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
CPU_TORCH_INDEX = "https://download.pytorch.org/whl/cpu"
SPACY_MODEL_VERSION = "3.8.0"
SPACY_MODEL_URL = (
    "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/"
    "en_core_web_sm-3.8.0-py3-none-any.whl"
    "#sha256=1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85"
)
INTERPRETER_CHECK = (
    "import platform, sys; "
    "sys.exit(not (platform.python_implementation() == 'CPython' "
    "and (3, 11) <= sys.version_info[:2] <= (3, 13) and sys.maxsize > 2**32))"
)


def supported_platform(system, machine):
    return machine.lower() in {
        "Windows": {"amd64", "x86_64"},
        "Darwin": {"arm64", "aarch64"},
        "Linux": {"amd64", "x86_64", "arm64", "aarch64"},
    }.get(system, ())


def runtime_environment(root, source, *, system):
    env = dict(source)
    models = Path(env.get("PILOT_SEARCH_MODELS", root / ".models")).expanduser()
    if not models.is_absolute():
        models = root / models
    default_data = Path.home() / (
        "Library/Application Support/Pilot3" if system == "Darwin" else ".pilot-search"
    )
    data = Path(env.get("PILOT_SEARCH_DATA", default_data)).expanduser()
    if not data.is_absolute():
        data = root / data
    env["PILOT_SEARCH_MODELS"] = str(models)
    env["PILOT_SEARCH_DATA"] = str(data)
    env.setdefault("PILOT_SEARCH_GRAPHITI_DATABASE", str(data / "memory.relate"))
    env.setdefault("PILOT_SEARCH_GRAPHITI_EMBEDDER", str(models / "encoder"))
    for variable, relative in (
        ("PILOT_SEARCH_GRAPH_SNAPSHOT", "graph.json"),
        ("PILOT_SEARCH_GRAPH_VECTORS", "topic/embeddings.json"),
    ):
        path = models / "graph" / "pilot-2080" / relative
        if not path.is_file():
            path = root / "data" / "semopenalex" / relative
        if path.is_file():
            env.setdefault(variable, str(path))
    return env


def dependencies(root):
    pinned = {"en_core_web_sm": SPACY_MODEL_VERSION}
    for filename in ("requirements-desktop.txt", "requirements-research.txt"):
        for line in (root / filename).read_text(encoding="utf-8").splitlines():
            name, separator, version = line.partition("==")
            if separator:
                pinned[name] = version
    return pinned


def install_dependencies(python, *, root, system):
    pinned = dependencies(root)
    command = (
        "from importlib.metadata import distributions; import json; "
        "print(json.dumps({d.metadata['Name'].lower().replace('-', '_'): d.version "
        "for d in distributions() if d.metadata['Name']}))"
    )
    installed = json.loads(subprocess.check_output([python, "-I", "-c", command], cwd=root))
    missing = [name for name, version in pinned.items()
               if installed.get(name.replace("-", "_"), "").split("+", 1)[0] != version]
    if not missing:
        return

    def pip(*args):
        subprocess.run([python, "-I", "-m", "pip", "--disable-pip-version-check", "--no-input", *args],
                       cwd=root, check=True)

    if "torch" in missing and system in {"Windows", "Linux"}:
        pip("install", "--only-binary=:all:", "--no-deps", "--index-url", CPU_TORCH_INDEX,
            f"torch=={pinned['torch']}+cpu")
    pip("install", "--only-binary=:all:", "-r", "requirements-desktop.txt")
    if "en_core_web_sm" in missing:
        bundled = root / ".models" / "wheels" / f"en_core_web_sm-{SPACY_MODEL_VERSION}-py3-none-any.whl"
        source = SPACY_MODEL_URL
        if bundled.is_file():
            source = bundled.as_uri() + "#" + SPACY_MODEL_URL.partition("#")[2]
        pip("install", source)
    pip("check")


def models_to_download(models, *, with_bart):
    return tuple(kind for kind in (("encoder", "bart") if with_bart else ("encoder",))
                 if not all((models / kind / filename).is_file()
                            for filename in ("config.json", "tokenizer.json", "model.safetensors")))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup-only", action="store_true", help="prepare dependencies and models without serving")
    parser.add_argument("--no-browser", action="store_true", help="leave the browser closed")
    parser.add_argument("--with-bart", action="store_true", help="also prepare the optional BART experiment model")
    parser.add_argument("--port", type=int, default=os.environ.get("PILOT_SEARCH_PORT", "8011"))
    args = parser.parse_args(argv)
    system = platform.system()
    if not supported_platform(system, platform.machine()):
        parser.error("Use Windows x64, macOS Apple Silicon, or glibc Linux x64/ARM64.")
    if subprocess.run([sys.executable, "-I", "-c", INTERPRETER_CHECK]).returncode:
        parser.error("Install 64-bit CPython 3.11, 3.12 or 3.13.")
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535.")

    venv = Path(os.environ.get("PILOT3_ENV", ROOT / ".venv")).expanduser().resolve()
    python = venv / ("Scripts/python.exe" if system == "Windows" else "bin/python")
    try:
        if not python.is_file():
            subprocess.run([sys.executable, "-m", "venv", str(venv)], cwd=ROOT, check=True)
        if subprocess.run([python, "-I", "-c", INTERPRETER_CHECK]).returncode:
            parser.error(f"The environment at {venv} requires 64-bit CPython 3.11–3.13. Set PILOT3_ENV to a new path.")
        install_dependencies(python, root=ROOT, system=system)
        env = runtime_environment(ROOT, os.environ, system=system)
        for model in models_to_download(Path(env["PILOT_SEARCH_MODELS"]), with_bart=args.with_bart):
            subprocess.run([python, "-B", "-m", "pilot_search", "models", model], cwd=ROOT, env=env, check=True)
        if args.setup_only:
            print(f"Pilot 3 environment ready: {venv}")
            return 0
        command = [python, "-B", "-m", "pilot_search", "serve", "--port", str(args.port)]
        if not args.no_browser:
            command.append("--open-browser")
        return subprocess.run(command, cwd=ROOT, env=env).returncode
    except subprocess.CalledProcessError as error:
        print(f"Pilot 3 setup failed (exit code {error.returncode}). See the error above.", file=sys.stderr)
        return error.returncode
    except OSError as error:
        print(f"Pilot 3 could not start: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
