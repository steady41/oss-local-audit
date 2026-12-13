#!/usr/bin/env python3
"""Agent169: verify Open WebUI candidate A (write-grant holder manages sharing).

Flow (local CI server only, ephemeral DB):
 owner signup (first user -> admin) -> re-enable signup via admin config
 -> signup writer/third/readonly (DEFAULT_USER_ROLE=user)
 -> owner creates model, grants writer=write + readonly=read
 -> CONTROL readonly access/update (expect 400 models.py) before exploit
 -> writer access/update adding third=read (candidate A)
 -> owner GET model: grant_applied? third GET model: effective?
 -> CONTROL owner access/update restore (expect 200)
 -> BONUS folder contrast: owner folder, writer write grant, writer
   access/update expect 403 (folders.py owner-only)
 -> BONUS knowledge: owner create, writer write grant, writer
   access/update adding third; recorded only, non-fatal if create fails
   (slim/vector embedding path may block knowledge creation).

Prints statuses/booleans only. Never prints tokens or passwords.
Exit 0 iff writer_update_status==200 and grant_applied and
readonly_control_status in (400,401,403). Folder/knowledge bonus
failures do not affect exit code.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8765").rstrip("/")
PW = "Agent169Test!42x"

results = {}


def call(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode(errors="replace")
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except Exception:
            parsed = {"detail": raw[:200]}
        return e.code, parsed
    except Exception as e:  # connection errors etc.
        return 0, {"error": type(e).__name__}


def signup(name, email):
    st, b = call("POST", "/api/v1/auths/signup",
                 body={"name": name, "email": email, "password": PW,
                       "profile_image_url": "/user.png"})
    return st, b


def grant(uid, perm):
    return {"principal_type": "user", "principal_id": uid, "permission": perm}


def grants_of(body):
    if isinstance(body, dict):
        return body.get("access_grants") or []
    return []


def has_grant(body, uid, perm):
    return any(g.get("principal_id") == uid and g.get("permission") == perm
               for g in grants_of(body))


def main():
    # --- owner (first signup -> admin) ---
    st, owner = signup("Owner", "owner169@example.com")
    results["owner_signup_status"] = st
    results["owner_role"] = owner.get("role")
    otok, oid = owner.get("token"), owner.get("id")
    if not otok or not oid:
        print(json.dumps(results, indent=2))
        print("VERDICT blocked: owner signup failed")
        return 2

    # Re-enable signup (auto-disabled after first user): GET->flip->POST admin config.
    st, cfg = call("GET", "/api/v1/auths/admin/config", token=otok)
    results["admin_config_get_status"] = st
    cfg_status = 0
    if st == 200 and isinstance(cfg, dict):
        cfg["ENABLE_SIGNUP"] = True
        cfg_status, _ = call("POST", "/api/v1/auths/admin/config", token=otok, body=cfg)
    results["admin_config_enable_signup_status"] = cfg_status

    users = {}
    for label, name, email in [
        ("writer", "Writer", "writer169@example.com"),
        ("third", "Third", "third169@example.com"),
        ("readonly", "Readonly", "readonly169@example.com"),
    ]:
        st, b = signup(name, email)
        via = "signup"
        if not (st == 200 and b.get("token")):
            # Fallback: admin /add (recorded; signup path attempted first)
            st, b = call("POST", "/api/v1/auths/add", token=otok,
                         body={"name": name, "email": email, "password": PW,
                               "role": "user", "profile_image_url": "/user.png"})
            via = "add_fallback"
        results[f"{label}_create_status"] = st
        results[f"{label}_create_via"] = via
        results[f"{label}_role"] = b.get("role")
        users[label] = (b.get("id"), b.get("token"))
        if not b.get("id") or not b.get("token"):
            print(json.dumps(results, indent=2))
            print(f"VERDICT blocked: {label} creation failed")
            return 2
    wid, wtok = users["writer"]
    tid, ttok = users["third"]
    rid, rtok = users["readonly"]

    # --- owner creates model preset ---
    st, model = call("POST", "/api/v1/models/create", token=otok, body={
        "id": "agent169-model-1", "name": "Agent169 Model",
        "meta": {}, "params": {}, "access_grants": []})
    results["model_create_status"] = st
    mid = model.get("id") or "agent169-model-1"
    if st != 200:
        print(json.dumps(results, indent=2))
        print("VERDICT blocked: model create failed")
        return 2

    upd = "/api/v1/models/model/access/update"
    # owner grants writer=write, readonly=read
    st, b = call("POST", upd, token=otok, body={"id": mid, "access_grants": [
        grant(wid, "write"), grant(rid, "read")]})
    results["owner_initial_grant_status"] = st

    # --- CONTROL: readonly holder tries access/update (before exploit) ---
    st, _ = call("POST", upd, token=rtok, body={"id": mid, "access_grants": [
        grant(wid, "write"), grant(rid, "read"), grant(tid, "read")]})
    results["readonly_control_status"] = st

    # --- CANDIDATE A: writer (write grant, sharing.models=true via env) ---
    st, b = call("POST", upd, token=wtok, body={"id": mid, "access_grants": [
        grant(wid, "write"), grant(tid, "read")]})
    results["writer_update_status"] = st
    results["writer_update_returned_third_read"] = has_grant(b, tid, "read")

    # --- verify as owner + effective access as third ---
    st, b = call("GET", f"/api/v1/models/model?id={mid}", token=otok)
    results["owner_get_model_after_status"] = st
    results["grant_applied"] = bool(st == 200 and has_grant(b, tid, "read"))
    st3, _ = call("GET", f"/api/v1/models/model?id={mid}", token=ttok)
    results["third_get_model_status"] = st3

    # --- CONTROL: owner access/update works ---
    st, _ = call("POST", upd, token=otok, body={"id": mid, "access_grants": [
        grant(wid, "write"), grant(rid, "read")]})
    results["owner_update_status"] = st

    # --- BONUS folder contrast (owner-only sharing management) ---
    try:
        st, folder = call("POST", "/api/v1/folders/", token=otok,
                          body={"name": "agent169-folder"})
        results["folder_create_status"] = st
        fid = folder.get("id") if isinstance(folder, dict) else None
        if fid:
            st, _ = call("POST", f"/api/v1/folders/{fid}/access/update", token=otok,
                         body={"access_grants": [grant(wid, "write")]})
            results["folder_owner_grant_writer_status"] = st
            st, _ = call("POST", f"/api/v1/folders/{fid}/access/update", token=wtok,
                         body={"access_grants": [grant(wid, "write"), grant(tid, "read")]})
            results["folder_writer_update_status"] = st
    except Exception as e:
        results["folder_bonus_error"] = type(e).__name__

    # --- BONUS knowledge (same gate pattern; create may hit vector path) ---
    try:
        st, kb = call("POST", "/api/v1/knowledge/create", token=otok,
                      body={"name": "agent169-kb", "description": "agent169",
                            "access_grants": []})
        results["knowledge_create_status"] = st
        kid = kb.get("id") if isinstance(kb, dict) else None
        if kid:
            st, _ = call("POST", f"/api/v1/knowledge/{kid}/access/update", token=otok,
                         body={"access_grants": [grant(wid, "write")]})
            results["knowledge_owner_grant_writer_status"] = st
            st, _ = call("POST", f"/api/v1/knowledge/{kid}/access/update", token=wtok,
                         body={"access_grants": [grant(wid, "write"), grant(tid, "read")]})
            results["knowledge_writer_update_status"] = st
            st, b = call("GET", f"/api/v1/knowledge/{kid}", token=otok)
            results["knowledge_grant_applied"] = bool(st == 200 and has_grant(b, tid, "read"))
    except Exception as e:
        results["knowledge_bonus_error"] = type(e).__name__

    print(json.dumps(results, indent=2))
    confirmed = (results.get("writer_update_status") == 200
                 and results.get("grant_applied") is True
                 and results.get("readonly_control_status") in (400, 401, 403)
                 and results.get("owner_update_status") == 200)
    print("VERDICT confirmed-CI" if confirmed else "VERDICT refuted-or-blocked-see-booleans")
    return 0 if confirmed else 1


if __name__ == "__main__":
    sys.exit(main())
