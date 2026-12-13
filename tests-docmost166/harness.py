#!/usr/bin/env python3
"""Agent166 Docmost C1 runtime verify (local CI only, loopback).

Writer creates page + top-level comment (ZZMARKER166). Reader (space reader,
allowViewerComments=true) attempts resolve on writer's comment: the C1
hypothesis (comment.controller resolve => validateCanComment only;
comment.service resolve => no creator/editor gate).
Controls: reader update others' comment (creator-only), reader delete
others' comment (owner-or-space-admin), writer resolve own comment.
Prints booleans/status ints only; never prints tokens, cookies, passwords,
comment content, ids, or DATABASE_URL.
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:3000/api").rstrip("/")
DBURL = os.environ.get("DATABASE_URL", "")
OUT = os.environ.get("RESULTS_JSON", "agent166_results.json")
MARKER = "ZZMARKER166"
PW = "Agent166-throwaway-pw-1"

R = {
    "setup_pass": False,
    "writer_create_page_pass": False,
    "writer_create_comment_pass": False,
    "allow_viewer_comments_pass": False,
    "spaces_update_allow_viewer_status": 0,
    "reader_update_others_denied": False,
    "reader_delete_others_denied": False,
    "reader_resolve_others_status_200": False,
    "reader_resolve_others_status": 0,
    "reader_update_others_status": 0,
    "reader_delete_others_status": 0,
    "db_resolved_at_set_after_reader_resolve": False,
    "db_resolved_by_is_reader_after_reader_resolve": False,
    "writer_resolve_own_status": 0,
    "writer_resolve_own_works": False,
    "db_writer_resolved_by_is_writer": False,
    "reader_reopen_others_status": 0,
    "reader_reopen_others_works": False,
    "c1_confirmed": False,
    "error_stage": "",
}


def b01(v):
    return "true" if v else "false"


def emit_final():
    for k in sorted(R.keys()):
        v = R[k]
        if isinstance(v, bool):
            print(f"AGENT166_{k.upper()}={b01(v)}")
        else:
            print(f"AGENT166_{k.upper()}={v}")
    with open(OUT, "w") as f:
        json.dump(R, f, indent=2, sort_keys=True)


def psql(sql):
    """Return stdout lines (list) or None on failure. Never prints the URL."""
    if not DBURL:
        return None
    try:
        p = subprocess.run(
            ["psql", DBURL, "-v", "ON_ERROR_STOP=1", "-t", "-A", "-F", "|", "-c", sql],
            capture_output=True, text=True, timeout=30,
        )
    except Exception:
        return None
    if p.returncode != 0:
        return None
    return [ln for ln in p.stdout.strip().splitlines() if ln.strip() != ""]


def q1(sql):
    rows = psql(sql)
    if not rows:
        return None
    return rows[0]


def esc(s):
    return str(s).replace("'", "''")


class Client:
    def __init__(self):
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))

    def post(self, path, body=None):
        data = json.dumps(body if body is not None else {}).encode()
        req = urllib.request.Request(
            BASE + path, data=data, method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8", "replace")
                st = resp.getcode()
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            st = e.code
        except Exception:
            return 0, None
        try:
            parsed = json.loads(raw) if raw else None
        except Exception:
            parsed = None
        if isinstance(parsed, dict) and "data" in parsed:
            parsed = parsed["data"]
        return st, parsed


def doc(text):
    return json.dumps({"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": text}]}]})


def invite_and_accept(owner, email, name):
    """Owner invites a member; token is read back from the local CI DB."""
    st, _ = owner.post("/workspace/invites/create",
                       {"emails": [email], "role": "member"})
    if st not in (200, 201):
        return None, st
    row = q1("SELECT id || '|' || token FROM workspace_invitations "
             f"WHERE email = '{esc(email)}' ORDER BY created_at DESC LIMIT 1;")
    if not row or "|" not in row:
        return None, 0
    inv_id, token = row.split("|", 1)
    fresh = Client()
    st2, _ = fresh.post("/workspace/invites/accept", {
        "invitationId": inv_id, "token": token,
        "name": name, "password": PW})
    if st2 not in (200, 201):
        return None, st2
    uid = q1(f"SELECT id FROM users WHERE email = '{esc(email)}' LIMIT 1;")
    return (fresh, uid), 200


def main():
    owner = Client()
    st, ws = owner.post("/auth/setup", {
        "name": "Owner166", "email": "owner166@example.test",
        "password": PW, "workspaceName": "Ws166", "hostname": "ws166"})
    ws_id = ws.get("id") if isinstance(ws, dict) else None
    if st not in (200, 201) or not ws_id:
        R["error_stage"] = "auth_setup"
        emit_final()
        return 0

    w, _ = invite_and_accept(owner, "writer166@example.test", "Writer166")
    r, _ = invite_and_accept(owner, "reader166@example.test", "Reader166")
    if not w or not r or not w[1] or not r[1]:
        R["error_stage"] = "invite_accept"
        emit_final()
        return 0
    writer, writer_id = w
    reader, reader_id = r
    R["setup_pass"] = True

    st, space = owner.post("/spaces/create",
                           {"name": "Space166", "slug": "space166"})
    space_id = space.get("id") if isinstance(space, dict) else None
    if st not in (200, 201) or not space_id:
        R["setup_pass"] = False
        R["error_stage"] = "space_create"
        emit_final()
        return 0

    st, _ = owner.post("/spaces/update",
                       {"spaceId": space_id, "allowViewerComments": True})
    R["spaces_update_allow_viewer_status"] = st
    # OSS self-hosted: enabling allowViewerComments via API is EE-license
    # gated (space.service Feature.VIEWER_COMMENTS via LicenseCheckService,
    # EE module absent => always false). The comment paths trust the DB
    # setting with no license re-check, so set the exact JSON shape that
    # SpaceRepo.updateCommentSettings writes, simulating a licensed
    # workspace that enabled it, and verify by DB readback.
    psql("UPDATE spaces SET settings = COALESCE(settings, '{}'::jsonb) "
         "|| '{\"comments\":{\"allowViewerComments\":true}}'::jsonb "
         f"WHERE id = '{esc(space_id)}';")
    row = q1("SELECT coalesce(settings->'comments'->>'allowViewerComments','') "
             f"FROM spaces WHERE id = '{esc(space_id)}';")
    R["allow_viewer_comments_pass"] = bool(row) and row.strip() == "true"
    if not R["allow_viewer_comments_pass"]:
        R["setup_pass"] = False
        R["error_stage"] = "allow_viewer_comments_db"
        emit_final()
        return 0

    st1, _ = owner.post("/spaces/members/add", {
        "spaceId": space_id, "role": "writer",
        "userIds": [writer_id], "groupIds": []})
    st2, _ = owner.post("/spaces/members/add", {
        "spaceId": space_id, "role": "reader",
        "userIds": [reader_id], "groupIds": []})
    if st1 not in (200, 201) or st2 not in (200, 201):
        R["setup_pass"] = False
        R["error_stage"] = "space_members_add"
        emit_final()
        return 0

    st, page = writer.post("/pages/create", {
        "spaceId": space_id, "title": f"Page {MARKER}"})
    page_id = page.get("id") if isinstance(page, dict) else None
    R["writer_create_page_pass"] = bool(page_id) and st in (200, 201)
    if not page_id:
        R["setup_pass"] = False
        R["error_stage"] = "page_create"
        emit_final()
        return 0

    st, comment = writer.post("/comments/create", {
        "pageId": page_id, "content": doc(f"{MARKER}-1"), "type": "page"})
    cid = comment.get("id") if isinstance(comment, dict) else None
    R["writer_create_comment_pass"] = bool(cid) and st in (200, 201)
    if not cid:
        R["setup_pass"] = False
        R["error_stage"] = "comment_create"
        emit_final()
        return 0

    # Controls first (reader is not creator, not space admin): expect denied.
    st, _ = reader.post("/comments/update", {
        "commentId": cid, "content": doc(f"{MARKER}-hijack")})
    R["reader_update_others_status"] = st
    R["reader_update_others_denied"] = st in (401, 403, 404)

    st, _ = reader.post("/comments/delete", {"commentId": cid})
    R["reader_delete_others_status"] = st
    R["reader_delete_others_denied"] = st in (401, 403, 404)

    # C1 probe: reader resolves writer's top-level comment.
    st, resolved = reader.post("/comments/resolve",
                               {"commentId": cid, "resolved": True})
    R["reader_resolve_others_status"] = st
    R["reader_resolve_others_status_200"] = st == 200

    row = q1("SELECT (resolved_at IS NOT NULL)::text || '|' || "
             "coalesce(resolved_by_id::text,'') FROM comments "
             f"WHERE id = '{esc(cid)}';")
    if row and "|" in row:
        at_set, by = row.split("|", 1)
        R["db_resolved_at_set_after_reader_resolve"] = at_set in ("t", "true")
        R["db_resolved_by_is_reader_after_reader_resolve"] = \
            bool(by) and by.strip() == str(reader_id).strip()

    # Control: writer resolves own (second) comment.
    st, c2 = writer.post("/comments/create", {
        "pageId": page_id, "content": doc(f"{MARKER}-2"), "type": "page"})
    cid2 = c2.get("id") if isinstance(c2, dict) else None
    if cid2:
        st, _ = writer.post("/comments/resolve",
                            {"commentId": cid2, "resolved": True})
        R["writer_resolve_own_status"] = st
        R["writer_resolve_own_works"] = st == 200
        row = q1("SELECT coalesce(resolved_by_id::text,'') FROM comments "
                 f"WHERE id = '{esc(cid2)}';")
        R["db_writer_resolved_by_is_writer"] = bool(row) and \
            row.strip() == str(writer_id).strip()

    # Bonus: reader reopens the first comment (after readbacks above).
    st, _ = reader.post("/comments/resolve",
                        {"commentId": cid, "resolved": False})
    R["reader_reopen_others_status"] = st
    R["reader_reopen_others_works"] = st == 200

    R["c1_confirmed"] = bool(
        R["reader_resolve_others_status_200"]
        and R["db_resolved_at_set_after_reader_resolve"]
        and R["db_resolved_by_is_reader_after_reader_resolve"])
    emit_final()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        R["error_stage"] = "exception"
        try:
            emit_final()
        except Exception:
            print("AGENT166_ERROR_STAGE=exception")
            print("AGENT166_C1_CONFIRMED=false")
