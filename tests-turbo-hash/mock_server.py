#!/usr/bin/env python3
"""Loopback mock Turborepo remote-cache server (127.0.0.1 only).

Copied/adapted from tests-turbo/mock_server.py (HP2 turbo-chain). Extended
for team/token composability: every request is logged with the query params
(teamId/slug values are dummy names, safe to log) and the Authorization
header LENGTH only (value never stored or logged).
"""
import json, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

STATE = {"mode": "learn", "poison_hash": None, "poison_bytes": b"", "captures": {}, "log": []}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _h(self):
        u = urlparse(self.path)
        path = u.path
        query = {k: v[0] for k, v in parse_qs(u.query).items() if v}
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length and self.command in ("PUT", "POST") else b""
        m = re.match(r"^/v8/artifacts/([^/]+)$", path)
        ahash = m.group(1) if m and m.group(1) != "status" else None
        auth = self.headers.get("Authorization") or ""
        STATE["log"].append({"method": self.command, "path": path, "hash": ahash,
                             "query": query,
                             "teamId": query.get("teamId"),
                             "slug": query.get("slug"),
                             "auth_len": len(auth),
                             "auth": bool(auth),
                             "tag": bool(self.headers.get("x-artifact-tag")), "body_len": len(body)})
        if self.command == "OPTIONS":
            return self._send(200, b"", {"Access-Control-Allow-Origin": "*",
                                          "Access-Control-Allow-Methods": "*",
                                          "Access-Control-Allow-Headers": "*"})
        if path.startswith("/v8/artifacts/status"):
            return self._send(200, json.dumps({"status": "enabled"}).encode())
        if self.command == "PUT" and ahash:
            STATE["captures"][ahash] = body
            return self._send(200, b"{}")
        if self.command == "POST" and path == "/v8/artifacts":
            return self._send(404, b'{"error":"mock miss"}')
        if ahash and STATE["mode"] == "poison" and ahash == STATE["poison_hash"]:
            if self.command == "HEAD":
                return self._send(200, b"", {"x-artifact-duration": "42"})
            if self.command == "GET":  # NO x-artifact-tag: unsigned poison
                return self._send(200, STATE["poison_bytes"], {"x-artifact-duration": "42"})
        return self._send(404, b'{"error":"mock miss"}')

    do_GET = do_PUT = do_POST = do_HEAD = do_OPTIONS = _h


def make_server(port):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    return srv
