#!/usr/bin/env python3
"""Agent192 Docmost C2 runtime verify (local CI only, loopback).

Hypothesis (agent159 section C2): POST /pages/info and /pages/history
(+ /history/info) never check page.deletedAt; pageRepo.findById is
unfiltered. A space Reader retaining the page UUID can read trashed
content, while the trash list requires space Edit.

Setup: writer creates page titled/contents ZZMARKER192, a page_history
row is seeded in the local throwaway DB (simulating the collab history
recorder, which only writes on Yjs store; same DB-seed precedent as
agent166's EE setting), writer soft-trashes via POST /pages/delete.
Probes as reader: pages/info, pages/history, pages/history/info,
pages/trash (control). Controls: writer trash list contains page,
non-member (workspace member, not space member) pages/info denied.
If markdown-create content did not persist, page content is seeded in
the local DB (recorded by boolean) so the info probe stays meaningful.
Prints booleans/status ints only; never tokens, ids, or content.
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
OUT = os.environ.get("RESULTS_JSON", "agent192_results.json")
MARKER = "ZZMARKER192"
PW = "Agent192-throwaway-pw-1"

R = {
    "setup_pass": False,
    "writer_create_page_pass": False,
    "create_with_content_status": 0,
    "pre_trash_writer_info_content_marker": False,
    "db_content_seed_used": False,
    "db_content_seed_pass": False,
    "pre_trash_reader_info_200": False,
    "pre_trash_reader_marker_any": False,
    "db_history_seed_pass": False,
    "writer_trash_status": 0,
    "writer_trash_pass": False,
    "db_deleted_at_set": False,
    "reader_info_status": 0,
    "reader_info_title_marker": False,
    "reader_info_content_marker": False,
    "reader_info_marker_any": False,
    "pages_info_confirmed": False,
    "reader_history_status": 0,
    "reader_history_marker_any": False,
    "reader_history_has_items": False,
    "history_confirmed": False,
    "reader_history_info_status": 0,
    "reader_history_info_title_marker": False,
    "reader_history_info_content_marker": False,
    "reader_history_info_marker_any": False,
    "history_info_confirmed": False,
    "reader_trash_status": 0,
    "reader_trash_denied": False,
    "reader_trash_contains_page": False,
    "writer_trash_status": 0,
    "writer_trash_contains_page": False,
    "trash_list_control_holds": False,
    "outsider_info_status": 0,
    "outsider_info_denied": False,
    "outsider_info_marker_any": False,
    "c2_confirmed_any": False,
    "error_stage": "",
}


def b01(v):
    return "true" if v else "false"


def emit_final():
    for k in sorted(R.keys()):
        v = R[k]
        if isinstance(v, bool):
            print(f"AGENT192_{k.upper()}={b01(v)}")
        else:
            print(f"AGENT192_{k.upper()}={v}")
    with open(OUT, "w") as f:
        json.dump(R, f, indent=2, sort_keys=True)


def psql(sql):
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


def ser(obj):
    try:
        return json.dumps(obj) if obj is not None else ""
    except Exception:
        return ""


def marker_in(obj):
    return MARKER in ser(obj)


def content_marker_in(obj):
    if isinstance(obj, dict):
        return MARKER in ser(obj.get("content"))
    return False


def title_marker_in(obj):
    if isinstance(obj, dict):
        return MARKER in ser(obj.get("title"))
    return False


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


def invite_and_accept(owner, email, name):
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
        "name": "Owner192", "email": "owner192@example.test",
        "password": PW, "workspaceName": "Ws192", "hostname": "ws192"})
    ws_id = ws.get("id") if isinstance(ws, dict) else None
    if st not in (200, 201) or not ws_id:
        R["error_stage"] = "auth_setup"
        emit_final()
        return 0

    w, _ = invite_and_accept(owner, "writer192@example.test", "Writer192")
    r, _ = invite_and_accept(owner, "reader192@example.test", "Reader192")
    o, _ = invite_and_accept(owner, "outsider192@example.test", "Outsider192")
    if not w or not r or not o or not w[1] or not r[1] or not o[1]:
        R["error_stage"] = "invite_accept"
        emit_final()
        return 0
    writer, writer_id = w
    reader, reader_id = r
    outsider, outsider_id = o
    R["setup_pass"] = True

    st, space = owner.post("/spaces/create",
                           {"name": "Space192", "slug": "space192"})
    space_id = space.get("id") if isinstance(space, dict) else None
    if st not in (200, 201) or not space_id:
        R["setup_pass"] = False
        R["error_stage"] = "space_create"
        emit_final()
        return 0

    st1, _ = owner.post("/spaces/members/add", {
        "spaceId": space_id, "role": "writer",
        "userIds": [writer_id], "groupIds": []})
    st2, _ = owner.post("/spaces/members/add", {
        "spaceId": space_id, "role": "reader",
        "userIds": [reader_id], "groupIds": []})
    # outsider192 intentionally NOT added to the space (non-member control)
    if st1 not in (200, 201) or st2 not in (200, 201):
        R["setup_pass"] = False
        R["error_stage"] = "space_members_add"
        emit_final()
        return 0

    # Writer creates page with marker in title + markdown content.
    st, page = writer.post("/pages/create", {
        "spaceId": space_id, "title": f"Page {MARKER}",
        "content": f"# {MARKER}\n\nBody {MARKER} text.",
        "format": "markdown"})
    R["create_with_content_status"] = st
    page_id = page.get("id") if isinstance(page, dict) else None
    if not page_id:
        st, page = writer.post("/pages/create", {
            "spaceId": space_id, "title": f"Page {MARKER}"})
        page_id = page.get("id") if isinstance(page, dict) else None
    R["writer_create_page_pass"] = bool(page_id) and st in (200, 201)
    if not page_id:
        R["setup_pass"] = False
        R["error_stage"] = "page_create"
        emit_final()
        return 0

    # Pre-trash sanity: writer info content marker; DB-seed content if absent.
    st, info = writer.post("/pages/info", {"pageId": page_id})
    R["pre_trash_writer_info_content_marker"] = content_marker_in(info)
    if not R["pre_trash_writer_info_content_marker"]:
        R["db_content_seed_used"] = True
        doc = {"type": "doc", "content": [
            {"type": "paragraph", "content": [
                {"type": "text", "text": f"Body {MARKER} text."}]}]}
        psql("UPDATE pages SET content = '" + esc(json.dumps(doc)) +
             "'::jsonb, text_content = '" + esc(f"Body {MARKER} text.") +
             f"' WHERE id = '{esc(page_id)}';")
        st, info = writer.post("/pages/info", {"pageId": page_id})
        R["db_content_seed_pass"] = content_marker_in(info)

    # Pre-trash: reader can view via UUID (baseline for post-trash probe).
    st, info = reader.post("/pages/info", {"pageId": page_id})
    R["pre_trash_reader_info_200"] = st == 200
    R["pre_trash_reader_marker_any"] = marker_in(info)

    # Seed one history row exactly as saveHistory would (local DB only),
    # simulating a prior collab edit recorded before trashing.
    row = q1(
        "INSERT INTO page_history (page_id, slug_id, title, content, icon, "
        "cover_photo, last_updated_by_id, space_id, workspace_id, contributor_ids) "
        "SELECT id, slug_id, title, content, icon, cover_photo, "
        "COALESCE(last_updated_by_id, creator_id), space_id, workspace_id, "
        "'{}'::uuid[] FROM pages "
        f"WHERE id = '{esc(page_id)}' RETURNING id;")
    history_id = row.strip() if row else None
    R["db_history_seed_pass"] = bool(history_id)
    if not history_id:
        R["setup_pass"] = False
        R["error_stage"] = "history_seed"
        emit_final()
        return 0

    # Writer soft-trashes the page (no permanentlyDelete).
    st, _ = writer.post("/pages/delete", {"pageId": page_id})
    R["writer_trash_status"] = st
    R["writer_trash_pass"] = st == 200
    row = q1("SELECT (deleted_at IS NOT NULL)::text FROM pages "
             f"WHERE id = '{esc(page_id)}';")
    R["db_deleted_at_set"] = bool(row) and row.strip() in ("t", "true")
    if not R["db_deleted_at_set"]:
        R["error_stage"] = "db_deleted_at_not_set"
        emit_final()
        return 0

    # --- C2 probes as space Reader (retained UUID knowledge) ---
    st, info = reader.post("/pages/info", {"pageId": page_id})
    R["reader_info_status"] = st
    R["reader_info_title_marker"] = title_marker_in(info)
    R["reader_info_content_marker"] = content_marker_in(info)
    R["reader_info_marker_any"] = marker_in(info)
    R["pages_info_confirmed"] = bool(
        st == 200 and R["reader_info_marker_any"])

    st, hist = reader.post("/pages/history", {"pageId": page_id, "limit": 10})
    R["reader_history_status"] = st
    items = hist.get("items") if isinstance(hist, dict) else None
    R["reader_history_has_items"] = bool(items)
    R["reader_history_marker_any"] = marker_in(hist)
    R["history_confirmed"] = bool(
        st == 200 and R["reader_history_has_items"] and R["reader_history_marker_any"])

    st, hinfo = reader.post("/pages/history/info", {"historyId": history_id})
    R["reader_history_info_status"] = st
    R["reader_history_info_title_marker"] = title_marker_in(hinfo)
    R["reader_history_info_content_marker"] = content_marker_in(hinfo)
    R["reader_history_info_marker_any"] = marker_in(hinfo)
    R["history_info_confirmed"] = bool(
        st == 200 and R["reader_history_info_marker_any"])

    # Trash-list control: reader (no space Edit) must be denied.
    st, trash = reader.post("/pages/trash", {"spaceId": space_id, "limit": 10})
    R["reader_trash_status"] = st
    R["reader_trash_denied"] = st in (401, 403, 404)
    R["reader_trash_contains_page"] = str(page_id) in ser(trash)

    # Writer control: trash list contains the trashed page.
    st, trash_w = writer.post("/pages/trash", {"spaceId": space_id, "limit": 10})
    R["writer_trash_status"] = st
    R["writer_trash_contains_page"] = str(page_id) in ser(trash_w)

    R["trash_list_control_holds"] = bool(
        R["reader_trash_denied"] and not R["reader_trash_contains_page"]
        and st == 200 and R["writer_trash_contains_page"])

    # Non-member control: workspace member outside the space.
    st, oinfo = outsider.post("/pages/info", {"pageId": page_id})
    R["outsider_info_status"] = st
    R["outsider_info_denied"] = st in (401, 403, 404)
    R["outsider_info_marker_any"] = marker_in(oinfo)

    R["c2_confirmed_any"] = bool(
        R["pages_info_confirmed"] or R["history_confirmed"]
        or R["history_info_confirmed"])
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
            print("AGENT192_ERROR_STAGE=exception")
            print("AGENT192_C2_CONFIRMED_ANY=false")
