import errno
import json
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import urlopen

from pilot_search.query import DEFAULT_ROUTER, DEFAULT_SLOTS
from pilot_search.query.completion import thinking_mode
from pilot_search.search import search
from pilot_search.transport import DataSourceError


ASSETS = {
    "/": ("research.html", "text/html; charset=utf-8"),
    "/pilot": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/research": ("research.html", "text/html; charset=utf-8"),
    "/research.css": ("research.css", "text/css; charset=utf-8"),
    "/research.js": ("research.js", "text/javascript; charset=utf-8"),
}


class SearchHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        asset = ASSETS.get(self.path)
        if asset is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        filename, content_type = asset
        body = Path(__file__).with_name(filename).read_bytes()
        self._send(HTTPStatus.OK, content_type, body)

    def do_POST(self):
        research_prefix = "/api/research/"
        if self.path != "/api/search" and not self.path.startswith(research_prefix):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if self.headers.get_content_type() != "application/json":
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "请发送 JSON 请求"})
            return

        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                raise ValueError("invalid body length")
            payload = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("invalid query")
            if self.path == "/api/search" and not isinstance(payload.get("query"), str):
                raise ValueError("invalid query")
            choices = payload.get("author_choices", {})
            thinking = payload.get("thinking", False)
            if type(thinking) is not bool:
                raise ValueError("invalid thinking setting")
            if not isinstance(choices, dict) or any(
                not key.isdecimal() or not isinstance(value, str) for key, value in choices.items()
            ):
                raise ValueError("invalid author choices")
        except ValueError:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "请提供有效的搜索内容"})
            return

        try:
            if self.path.startswith(research_prefix):
                with thinking_mode(thinking):
                    payload = self.server.research_session().request(self.path.removeprefix(research_prefix), payload)
                self._json(HTTPStatus.OK, payload)
                return
            result = search(
                payload["query"], slots=payload.get("slots", DEFAULT_SLOTS),
                router=payload.get("router", DEFAULT_ROUTER), author_choices=choices,
            )
        except ValueError as error:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        except DataSourceError:
            self._json(HTTPStatus.BAD_GATEWAY, {"error": "Acemap 或辅助服务暂时不可用，请稍后重试"})
            return
        except ImportError:
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "请先安装期末版的 requirements-research.txt。"})
            return

        self._json(HTTPStatus.OK, asdict(result))

    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, "application/json; charset=utf-8", body)

    def _send(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class SearchServer(ThreadingHTTPServer):
    def __init__(self, port):
        from threading import Lock

        super().__init__(("127.0.0.1", port), SearchHandler)
        self._research_lock = Lock()
        self._research_session = None

    def research_session(self):
        from pilot_search.workflow.runtime import create_research_session

        with self._research_lock:
            if self._research_session is None:
                self._research_session = create_research_session()
            return self._research_session

    def server_close(self):
        try:
            if self._research_session:
                self._research_session.reading.db.close()
            if self._research_session and self._research_session.memory:
                self._research_session.memory.close()
        finally:
            super().server_close()


def create_server(port=8000) -> ThreadingHTTPServer:
    return SearchServer(port)


def serve(port=8000, *, open_browser=False):
    try:
        server = create_server(port)
    except OSError as error:
        if not open_browser or (error.errno != errno.EADDRINUSE and getattr(error, "winerror", None) != 10048):
            raise
        url = f"http://127.0.0.1:{port}/"
        try:
            with urlopen(url, timeout=3) as response:
                same_app = b'id="reading-panel"' in response.read(65536)
        except OSError:
            same_app = False
        if not same_app:
            raise SystemExit(f"端口 {port} 已被占用。请用 --port 指定其他端口。") from error
        print(f"Acemap research assistant is already running: {url}", flush=True)
        webbrowser.open(url)
        return
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Acemap research assistant: {url}", flush=True)
        if open_browser:
            Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
