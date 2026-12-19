"""Run the whole app on your laptop: API + frontend on http://localhost:8000

    cd backend/src && python -m fogline.local_server [--seed] [--port 8000]

Uses the in-memory store (or DynamoDB if TABLE_NAME is set). Polly and Bedrock
are used if AWS credentials are present; otherwise the app falls back to
browser speech and the template briefing.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlparse

from . import api, demo

FRONTEND = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "frontend"))


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, ctype: str):
        self.send_response(status)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _api(self, method: str):
        u = urlparse(self.path)
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n).decode() if n else None
        status, payload = api.dispatch(method, u.path, dict(parse_qsl(u.query)), body)
        self._send(status, json.dumps(payload).encode(), "application/json")

    def do_POST(self):  # noqa: N802
        self._api("POST")

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        if u.path.startswith("/api/"):
            return self._api("GET")
        rel = u.path.lstrip("/") or "index.html"
        if rel == "config.js":
            return self._send(200, b'window.FOGLINE_CONFIG = { apiBase: "/api" };', "text/javascript")
        path = os.path.abspath(os.path.join(FRONTEND, rel))
        if not path.startswith(FRONTEND) or not os.path.isfile(path):
            return self._send(404, b"not found", "text/plain")
        with open(path, "rb") as fh:
            self._send(200, fh.read(), mimetypes.guess_type(path)[0] or "application/octet-stream")

    def log_message(self, fmt, *args):
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--seed", action="store_true", help="load demo readings and forecast")
    a = ap.parse_args()
    if a.seed:
        print("seeded", demo.seed_readings(), "readings,", demo.seed_forecast(), "forecast cells")
    print(f"FogLine on http://localhost:{a.port}  (frontend: {FRONTEND})")
    ThreadingHTTPServer(("0.0.0.0", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
