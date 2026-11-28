"""Tiny local-only HTTP server: serves the pages and /api/stats. Guarded against other websites."""
from __future__ import annotations

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlparse

from . import config, limits, live, login
from .stats import RANGES, compute

PAGES = {"/": "index.html", "/index.html": "index.html", "/popover": "popover.html"}
ASSETS = {"/static/style.css": ("style.css", "text/css"), "/static/common.js": ("common.js", "text/javascript")}
ACTIONS = {"statusline_on": limits.install_statusline, "statusline_off": limits.uninstall_statusline,
           "login_on": login.install, "login_off": login.uninstall,
           "live_on": lambda: live.set_enabled(True), "live_off": lambda: live.set_enabled(False),
           **{f"theme_{t}": (lambda t=t: config.set_theme(t)) for t in config.THEMES}}
TOKEN = secrets.token_urlsafe(16)  # pages embed this; actions require it, so other websites can't trigger them


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok_host(self) -> bool:
        # blocks DNS-rebinding: only requests addressed to localhost/127.0.0.1 are served
        if self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost"):
            return True
        self.send_error(403)
        return False

    def _send(self, body: bytes, ctype: str):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read(self, name: str) -> bytes:
        return resources.files("claude_tracker").joinpath("static/" + name).read_bytes()

    def do_GET(self):
        if not self._ok_host():
            return
        u = urlparse(self.path)
        if u.path == "/api/stats":
            q = parse_qs(u.query)
            rng = q.get("range", ["24h"])[0]
            self._send(json.dumps(compute(rng if rng in RANGES else "24h", q.get("model", [None])[0] or None)).encode(),
                       "application/json")
        elif u.path in PAGES:
            html = self._read(PAGES[u.path]).replace(b"__TOKEN__", TOKEN.encode()).replace(
                b"__THEME__", config.theme().encode())
            self._send(html, "text/html; charset=utf-8")
        elif u.path in ASSETS:
            name, ctype = ASSETS[u.path]
            self._send(self._read(name), ctype + "; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self):
        if not self._ok_host():
            return
        if urlparse(self.path).path != "/api/action" or self.headers.get("X-Token") != TOKEN:
            self.send_error(403)
            return
        try:
            name = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}").get("name")
        except ValueError:
            name = None
        fn = ACTIONS.get(name)
        if not fn:
            self.send_error(400)
            return
        self._send(json.dumps({"message": fn()}).encode(), "application/json")


def start() -> tuple[ThreadingHTTPServer, str]:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"
