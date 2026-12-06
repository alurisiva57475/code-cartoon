"""A tiny local web server for Code-to-Cartoon (standard library only).

It listens on 127.0.0.1, so only your own computer can reach it.
"""
from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from .engine import CodeTooLong, trace

PAGE_FILE = Path(__file__).with_name("page.html")
PRELOAD_SLOT = "/*PRELOAD_START*/null/*PRELOAD_END*/"
MAX_BODY = 100 * 1024


def load_page() -> str:
    return PAGE_FILE.read_text(encoding="utf-8")


def export_page(code: str, result: Dict[str, Any]) -> str:
    """A standalone HTML page with the trace baked in (no server needed to view it)."""
    data = json.dumps({"code": code, "trace": result}).replace("</", "<\\/")
    return load_page().replace(PRELOAD_SLOT, data)


class Handler(BaseHTTPRequestHandler):
    server_version = "CodeCartoon/0.1"

    def log_message(self, fmt: str, *args) -> None:
        pass

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: Dict[str, Any]) -> None:
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json")

    def _same_origin(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return False
        origin = self.headers.get("Origin")
        return not origin or (urlparse(origin).hostname or "") in ("127.0.0.1", "localhost")

    def do_GET(self) -> None:
        if not self._same_origin():
            return self._json(403, {"error": "Forbidden"})
        if urlparse(self.path).path == "/":
            return self._send(200, load_page().encode("utf-8"), "text/html; charset=utf-8")
        self._json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        if not self._same_origin():
            return self._json(403, {"error": "Forbidden"})
        route = urlparse(self.path).path
        if route not in ("/api/trace", "/api/export"):
            return self._json(404, {"error": "Not found"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                return self._json(413, {"error": "That request is too large."})
            code = json.loads(self.rfile.read(length).decode("utf-8")).get("code")
        except (ValueError, AttributeError):
            return self._json(400, {"error": "Bad request."})
        if not isinstance(code, str) or not code.strip():
            return self._json(400, {"error": "Type or paste some Python code first."})
        try:
            result = trace(code)
        except CodeTooLong as exc:
            return self._json(400, {"error": str(exc)})
        if route == "/api/trace":
            return self._json(200, result)
        self._send(200, export_page(code, result).encode("utf-8"), "text/html; charset=utf-8")


def make_server(port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(port: int = 8000, open_browser: bool = True) -> int:
    try:
        server = make_server(port)
    except OSError:
        print("error: port %d is already in use. Try: --port %d" % (port, port + 1))
        return 2
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    print("Code-to-Cartoon is running at %s\nPress Ctrl+C to stop." % url)
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0
