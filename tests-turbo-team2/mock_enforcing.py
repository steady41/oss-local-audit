#!/usr/bin/env python3
"""Enforcing loopback mock Turborepo remote-cache server (127.0.0.1 only).

Extends the IF/HP2 accept-all mock (tests-turbo-team/mock_server.py, kept
untouched there) with token<->team enforcement per agent44 SS1:

- In-memory token -> allowed-teams map. Dummy token VALUES are supplied by
  the probe runner at runtime (generated in-workflow, held only in memory)
  or via DUMMY_TOKEN_A / DUMMY_TOKEN_B env vars for standalone use. Values
  are never stored in logs / STATE["log"] / admin dump -- only the token
  label (A/B/unknown/missing) and the Authorization header LENGTH.
- Store keyed by (effective_team, hash): STATE["captures"][(team, hash)].
- _authorize() runs BEFORE any store lookup / store write / hit-map / status
  answer on PUT, GET, HEAD, POST, status, events and OPTIONS:
    401  missing / unknown Bearer token
    403  known token but wrong team, conflicting params, unknown
         team/slug, repeated distinct params, or (strict mode) no namespace
    404  authorized but artifact absent in the caller's scope
    200  authorized hit / PUT stored / status enabled
  Error bodies are generic JSON; no artifact bytes, no existence hint and
  no token echo on any denial.

Effective-team resolution (OUR mock policy choice, not a prod claim):
  teamId (must be team_-prefixed and known) and slug (resolved through
  SLUG_TO_TEAM) are both honoured when present; if both are present they
  MUST resolve to the same team, else 403 conflicting_team_params.
  If neither is present: strict mode (default, STATE["legacy"]=False,
  env MOCK_LEGACY_MODE unset) -> 403 missing_namespace. Legacy mode is an
  explicit opt-in flag (MOCK_LEGACY_MODE=1 / STATE["legacy"]=True) that
  scopes such requests to effective_team=None; the probe leaves it OFF
  and records that, so legacy behaviour is a documented compat variant,
  never the secure default exercised here.

Test-only admin endpoints (loopback mock, no real credentials involved):
  GET  /__admin/dump   -> {captures:[{team,hash,body_len,body_sha256[:12]}],
                           legacy, teams, slug_to_team, token_labels}
                           (no token values, no bodies)
  POST /__admin/reset  -> clears captures+log (probe normally resets in
                           process; this exists for external assertions)
"""
import hashlib, json, os, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TEAMS = {
    "team_OWN_TEAM_A": {"slug": "own-team-a"},
    "team_OWN_TEAM_B": {"slug": "own-team-b"},
}
SLUG_TO_TEAM = {v["slug"]: k for k, v in TEAMS.items()}
TEAM_A = "team_OWN_TEAM_A"
TEAM_B = "team_OWN_TEAM_B"

# label -> {"value": <in-memory only>, "teams": {allowed teamIds}}
TOKEN_MAP = {}

STATE = {
    "mode": "learn",
    "legacy": os.environ.get("MOCK_LEGACY_MODE") == "1",  # default OFF (strict)
    "poison_hash": None,
    "poison_bytes": b"",
    "captures": {},  # (effective_team_or_None, hash) -> body bytes
    "log": [],
}


def configure_tokens(token_a, token_b):
    """Register dummy token values in memory only. Never call with real
    credentials; values are compared in memory and never logged."""
    TOKEN_MAP.clear()
    if token_a:
        TOKEN_MAP["A"] = {"value": token_a, "teams": {TEAM_A}}
    if token_b:
        TOKEN_MAP["B"] = {"value": token_b, "teams": {TEAM_B}}


# Standalone fallback: env-supplied dummy values (still never logged).
if not TOKEN_MAP:
    configure_tokens(os.environ.get("DUMMY_TOKEN_A"), os.environ.get("DUMMY_TOKEN_B"))


def _label_for(auth_header):
    if not auth_header or not auth_header.startswith("Bearer "):
        return None, None
    value = auth_header[len("Bearer "):].strip()
    if not value:
        return None, None
    for label, rec in TOKEN_MAP.items():
        if rec["value"] == value:
            return label, rec
    return "unknown", None


def _authorize(handler, qs):
    """Return (http_code_or_None_if_pass, decision, label, effective_team,
    teamId_first, slug_first). Pure decision; performs no store access."""
    auth = handler.headers.get("Authorization") or ""
    label, rec = _label_for(auth)
    team_ids = [v for v in qs.get("teamId", []) if v != ""]
    slugs = [v for v in qs.get("slug", []) if v != ""]
    team_id = team_ids[0] if team_ids else None
    slug = slugs[0] if slugs else None
    if rec is None:
        return (401, "unauthenticated", label or "missing", None, team_id, slug)
    if len(set(team_ids)) > 1 or len(set(slugs)) > 1:
        return (403, "conflicting_team_params", label, None, team_id, slug)
    named = set()
    if team_id is not None:
        if not team_id.startswith("team_") or team_id not in TEAMS:
            return (403, "unknown_team", label, None, team_id, slug)
        named.add(team_id)
    if slug is not None:
        if slug not in SLUG_TO_TEAM:
            return (403, "unknown_slug", label, None, team_id, slug)
        named.add(SLUG_TO_TEAM[slug])
    if len(named) > 1:
        return (403, "conflicting_team_params", label, None, team_id, slug)
    if not named:
        if STATE.get("legacy"):
            return (None, "pass_legacy_no_namespace", label, None, team_id, slug)
        return (403, "missing_namespace", label, None, team_id, slug)
    effective = next(iter(named))
    if effective not in rec["teams"]:
        return (403, "not_member_of_team", label, effective, team_id, slug)
    return (None, "pass", label, effective, team_id, slug)


def admin_dump():
    caps = []
    for (team, ahash), body in sorted(STATE["captures"].items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        caps.append({
            "team": team,
            "hash": ahash,
            "body_len": len(body),
            "body_sha256_12": hashlib.sha256(body).hexdigest()[:12],
        })
    return {
        "legacy_mode": bool(STATE.get("legacy")),
        "teams": sorted(TEAMS.keys()),
        "slug_to_team": dict(SLUG_TO_TEAM),
        "token_labels": sorted(TOKEN_MAP.keys()),
        "captures": caps,
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", extra=None, content_type="application/octet-stream"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _err(self, code, decision):
        body = json.dumps({"error": decision}).encode()
        return self._send(code, body, content_type="application/json")

    def _h(self):
        u = urlparse(self.path)
        path = u.path
        qs = parse_qs(u.query)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length and self.command in ("PUT", "POST") else b""

        # Test-only admin endpoints: exempt from _authorize (loopback mock,
        # dummy data only, dump carries no token values and no bodies).
        if path == "/__admin/dump" and self.command == "GET":
            STATE["log"].append({"method": self.command, "path": path, "hash": None,
                                 "teamId": None, "slug": None,
                                 "auth_len": len(self.headers.get("Authorization") or ""),
                                 "token_label": "admin", "effective_team": None,
                                 "decision": "admin_dump", "http_status": 200,
                                 "tag": False, "body_len": 0})
            return self._send(200, json.dumps(admin_dump()).encode(), content_type="application/json")
        if path == "/__admin/reset" and self.command == "POST":
            STATE["captures"].clear()
            STATE["log"].clear()
            return self._send(200, b'{"reset":true}', content_type="application/json")

        m = re.match(r"^/v8/artifacts/([^/]+)$", path)
        is_status = path.startswith("/v8/artifacts/status")
        is_events = path == "/v8/artifacts/events"
        ahash = m.group(1) if m and m.group(1) not in ("status", "events") else None

        # Authorization BEFORE any lookup/store/hit-map/status answer.
        code, decision, label, effective, team_id, slug = _authorize(self, qs)
        auth = self.headers.get("Authorization") or ""
        entry = {"method": self.command, "path": path, "hash": ahash,
                 "teamId": team_id, "slug": slug,
                 "auth_len": len(auth), "token_label": label,
                 "effective_team": effective, "decision": decision,
                 "http_status": None,
                 "tag": bool(self.headers.get("x-artifact-tag")), "body_len": len(body)}
        STATE["log"].append(entry)

        def send(c, b=b"", extra=None, ct="application/octet-stream"):
            entry["http_status"] = c
            return self._send(c, b, extra, ct)

        if code is not None:
            entry["http_status"] = code
            return self._err(code, decision)

        if self.command == "OPTIONS":
            return send(200, b"", {"Access-Control-Allow-Origin": "*",
                                    "Access-Control-Allow-Methods": "*",
                                    "Access-Control-Allow-Headers": "*"})
        if is_status:
            return send(200, json.dumps({"status": "enabled"}).encode(),
                        ct="application/json")
        if is_events:
            return send(404, b'{"error":"mock miss"}', ct="application/json")
        if self.command == "POST" and path == "/v8/artifacts":
            try:
                hashes = json.loads(body.decode() or "{}").get("hashes") or []
            except Exception:
                hashes = []
            hits = {}
            for h in hashes:
                if (effective, h) in STATE["captures"]:
                    hits[h] = {"taskDurationMs": 42, "sha": None, "dirtyHash": None}
                else:
                    hits[h] = None
            return send(200, json.dumps(hits).encode(), ct="application/json")
        if self.command == "PUT" and ahash:
            STATE["captures"][(effective, ahash)] = body
            return send(200, b"{}")
        if ahash and self.command in ("GET", "HEAD"):
            key = (effective, ahash)
            if key in STATE["captures"]:
                if self.command == "HEAD":
                    return send(200, b"", {"x-artifact-duration": "42"})
                return send(200, STATE["captures"][key], {"x-artifact-duration": "42"})
            # Poison mode retained, scoped: only reached after _authorize
            # passed for `effective`, so poison is never served cross-team.
            if STATE["mode"] == "poison" and ahash == STATE["poison_hash"]:
                if self.command == "HEAD":
                    return send(200, b"", {"x-artifact-duration": "42"})
                return send(200, STATE["poison_bytes"], {"x-artifact-duration": "42"})
            return send(404, b'{"error":"mock miss"}', ct="application/json")
        return send(404, b'{"error":"mock miss"}', ct="application/json")

    do_GET = do_PUT = do_POST = do_HEAD = do_OPTIONS = _h


def make_server(port):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    return srv
