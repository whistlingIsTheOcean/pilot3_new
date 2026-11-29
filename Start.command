#!/bin/bash
set -eu
cd "$(dirname "$0")"
python_bin=""
for candidate in python3.12 python3.11 python3.13 python3 "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3.12"; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(not ((3, 10) <= sys.version_info[:2] <= (3, 13)))'; then
    python_bin="$candidate"
    break
  fi
done
if [ -z "$python_bin" ]; then
  echo "需要 Python 3.10–3.13。安装后请重新打开。"
  exit 1
fi
version=$("$python_bin" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
venv="${PILOT3_ENV:-$HOME/Library/Caches/Pilot3/venv-$version}"
if [ ! -x "$venv/bin/python" ]; then
  "$python_bin" -m venv "$venv"
fi
if ! "$venv/bin/python" -c 'from langgraph.graph import StateGraph; from transformers import AutoModel; import torch, graphiti_core, relate' 2>/dev/null; then
  "$venv/bin/python" -m pip install -r requirements-research.txt 'torch==2.6.0' 'transformers==4.57.6'
fi
export PILOT_SEARCH_DATA="${PILOT_SEARCH_DATA:-$HOME/Library/Application Support/Pilot3}"
export PILOT_SEARCH_GRAPHITI_DATABASE="${PILOT_SEARCH_GRAPHITI_DATABASE:-$PILOT_SEARCH_DATA/memory.relate}"
export PILOT_SEARCH_GRAPH_VECTORS="${PILOT_SEARCH_GRAPH_VECTORS:-$PWD/.models/graph/pilot-2080/topic/embeddings.json}"
export PILOT_SEARCH_GRAPH_SNAPSHOT="${PILOT_SEARCH_GRAPH_SNAPSHOT:-$PWD/.models/graph/pilot-2080/graph.json}"
export PYTHONDONTWRITEBYTECODE=1
exec "$venv/bin/python" - <<'PY'
import errno
import os
import webbrowser
from urllib.request import urlopen
from pilot_search.web import create_server

port = int(os.environ.get("PILOT_SEARCH_PORT", "8011"))
url = f"http://127.0.0.1:{port}/"
try:
    server = create_server(port)
except OSError as error:
    if error.errno != errno.EADDRINUSE:
        raise
    try:
        with urlopen(url, timeout=3) as response:
            already_running = b'id="reading-panel"' in response.read(65536)
    except OSError:
        already_running = False
    if not already_running:
        raise SystemExit(f"端口 {port} 已被其他程序使用。请设置 PILOT_SEARCH_PORT。")
    webbrowser.open(url)
else:
    with server:
        print(f"Pilot 3 已启动 {url}", flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
PY
