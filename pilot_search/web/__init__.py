import json
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pilot_search.query import DEFAULT_ROUTER, DEFAULT_SLOTS
from pilot_search.search import search
from pilot_search.transport import DataSourceError


ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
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
        if self.path != "/api/search":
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
            if not isinstance(payload, dict) or not isinstance(payload.get("query"), str):
                raise ValueError("invalid query")
            choices = payload.get("author_choices", {})
            if not isinstance(choices, dict) or any(
                not key.isdecimal() or not isinstance(value, str) for key, value in choices.items()
            ):
                raise ValueError("invalid author choices")
        except ValueError:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "请提供有效的搜索内容"})
            return

        try:
            result = search(
                payload["query"], slots=payload.get("slots", DEFAULT_SLOTS),
                router=payload.get("router", DEFAULT_ROUTER), author_choices=choices,
            )
        except ValueError as error:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        except DataSourceError:
            self._json(HTTPStatus.BAD_GATEWAY, {"error": "Acemap 暂时不可用，请稍后重试"})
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


def create_server(port=8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), SearchHandler)


def serve(port=8000):
    with create_server(port) as server:
        print(f"Pilot 3: http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
