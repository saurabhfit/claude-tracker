"""Tiny local-only HTTP server: serves the dashboard and /api/stats."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlparse

from .stats import compute


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silence
        pass

    def _send(self, body: bytes, ctype: str):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/stats":
            q = parse_qs(u.query)
            try:
                days = max(0, min(int(q.get("days", ["30"])[0]), 3650))
            except ValueError:
                days = 30
            self._send(json.dumps(compute(days or None)).encode(), "application/json")
        elif u.path in ("/", "/index.html"):
            html = resources.files("claude_tracker").joinpath("static/index.html").read_bytes()
            self._send(html, "text/html; charset=utf-8")
        else:
            self.send_error(404)


def start() -> tuple[ThreadingHTTPServer, str]:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"
