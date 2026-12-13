#!/usr/bin/env python3
"""Agent100 Directus C1 runtime check (CI-only, ephemeral local instance).

Prints ONLY AGENT100_RESULT key=value lines (statuses/booleans/counts).
Never prints tokens, passwords, response bodies, or emails.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("DIRECTUS_BASE", "http://127.0.0.1:8055").rstrip("/")
ADMIN_EMAIL = os.environ["AGENT100_ADMIN_EMAIL"]
ADMIN_PASSWORD = os.environ["AGENT100_ADMIN_PASSWORD"]
LOW_EMAIL = os.environ["AGENT100_LOW_EMAIL"]
LOW_PASSWORD = os.environ["AGENT100_LOW_PASSWORD"]
MARKER = "ZZMARKER-100-SECRET"
ENC_MARKER = "ZZMARKER-100-ENC"
COLLECTION = "secrets93"


def req(method, path, token=None, body=None, params=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        r.add_header("Content-Type", "application/json")
    if token:
        r.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        status = e.code
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = None
    return status, parsed, raw


def out(**kw):
    parts = []
    for k, v in kw.items():
        if isinstance(v, bool):
            v = "true" if v else "false"
        parts.append(f"{k}={v}")
    print("AGENT100_RESULT " + " ".join(parts), flush=True)


def data_of(parsed):
    if isinstance(parsed, dict) and isinstance(parsed.get("data"), (dict, list)):
        return parsed["data"]
    return None


def marker_in(obj, marker):
    return marker in json.dumps(obj, default=str)


def fatal(step, status):
    out(step=step, status=status, fatal="true")
    sys.exit(1)


def main():
    # 1. Admin login
    s, p, _ = req("POST", "/auth/login", body={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    admin = (data_of(p) or {}).get("access_token") if isinstance(data_of(p), dict) else None
    if s != 200 or not admin:
        fatal("admin_login", s)

    # 2. Collection secrets93 (agent91 R1 shape: id,title,status,secret_note; accountability all)
    coll_body = {
        "collection": COLLECTION,
        "meta": {"accountability": "all", "hidden": False},
        "schema": {},
        "fields": [
            {
                "field": "id",
                "type": "integer",
                "schema": {"data_type": "integer", "is_primary_key": True, "has_auto_increment": True, "is_nullable": False},
                "meta": {"hidden": True, "interface": "input", "readonly": True},
            },
            {
                "field": "title",
                "type": "string",
                "schema": {"data_type": "varchar", "length": 255, "is_nullable": True},
                "meta": {"interface": "input"},
            },
            {
                "field": "status",
                "type": "string",
                "schema": {"data_type": "varchar", "length": 255, "is_nullable": True, "default_value": "draft"},
                "meta": {
                    "interface": "select-dropdown",
                    "options": {"choices": [{"text": "Draft", "value": "draft"}, {"text": "Published", "value": "published"}]},
                },
            },
            {
                "field": "secret_note",
                "type": "text",
                "schema": {"data_type": "text", "is_nullable": True},
                "meta": {"interface": "input"},
            },
        ],
    }
    s_coll, _, _ = req("POST", "/collections", token=admin, body=coll_body)
    if s_coll not in (200, 201):
        fatal("create_collection", s_coll)

    # 3. Role + policy + access (v12 model: roles linked to policies via directus_access)
    s_role, p_role, _ = req("POST", "/roles", token=admin, body={"name": "editor100"})
    role_id = (data_of(p_role) or {}).get("id") if isinstance(data_of(p_role), dict) else None
    if s_role not in (200, 201) or not role_id:
        fatal("create_role", s_role)

    s_pol, p_pol, _ = req("POST", "/policies", token=admin, body={"name": "policy100"})
    policy_id = (data_of(p_pol) or {}).get("id") if isinstance(data_of(p_pol), dict) else None
    if s_pol not in (200, 201) or not policy_id:
        fatal("create_policy", s_pol)

    s_acc, _, _ = req("POST", "/access", token=admin, body={"role": role_id, "policy": policy_id})
    if s_acc not in (200, 201):
        fatal("create_access", s_acc)

    # 4. Permissions.
    # Primary (agent91 R1a): secrets93 read fields=[id,title,status], row filter status=published.
    # Fallback (agent91 R1b) if creation is refused (e.g. unlicensed custom-rule gate in v12):
    # no read permission on secrets93 at all. Both modes recorded; revisions grant is fields=* either way.
    fixture_mode = "no_target_read_R1b"
    s_perm_t, _, _ = req(
        "POST", "/permissions", token=admin,
        body={
            "policy": policy_id,
            "collection": COLLECTION,
            "action": "read",
            "fields": ["id", "title", "status"],
            "permissions": {"status": {"_eq": "published"}},
        },
    )
    if s_perm_t in (200, 201):
        fixture_mode = "title_only_published_R1a"

    # directus_revisions read * (typical History UI grant) -- core C1 prerequisite
    s_perm_r, _, _ = req(
        "POST", "/permissions", token=admin,
        body={"policy": policy_id, "collection": "directus_revisions", "action": "read", "fields": ["*"]},
    )

    # directus_activity: try scoped (user=$CURRENT_USER, agent91 app-minimal shape), else *
    s_perm_a, _, _ = req(
        "POST", "/permissions", token=admin,
        body={
            "policy": policy_id,
            "collection": "directus_activity",
            "action": "read",
            "fields": ["*"],
            "permissions": {"user": {"_eq": "$CURRENT_USER"}},
        },
    )
    activity_mode = "scoped_current_user"
    if s_perm_a not in (200, 201):
        s_perm_a, _, _ = req(
            "POST", "/permissions", token=admin,
            body={"policy": policy_id, "collection": "directus_activity", "action": "read", "fields": ["*"]},
        )
        activity_mode = "star_fallback"

    out(
        create_collection=s_coll, create_role=s_role, create_policy=s_pol, create_access=s_acc,
        perm_target_titleonly_status=s_perm_t, fixture_mode=fixture_mode,
        perm_revisions_status=s_perm_r, perm_activity_status=s_perm_a, activity_mode=activity_mode,
    )
    if s_perm_r not in (200, 201):
        fatal("perm_revisions", s_perm_r)

    # 5. Low-priv user in editor100 role
    s_user, _, _ = req(
        "POST", "/users", token=admin,
        body={"email": LOW_EMAIL, "password": LOW_PASSWORD, "role": role_id},
    )
    if s_user not in (200, 201):
        fatal("create_low_user", s_user)

    # 6. Admin creates item with secret (draft row), then PATCHes title (update snapshot path)
    s_item, p_item, _ = req(
        "POST", f"/items/{COLLECTION}", token=admin,
        body={"title": "orig100", "status": "draft", "secret_note": MARKER},
    )
    item_id = (data_of(p_item) or {}).get("id") if isinstance(data_of(p_item), dict) else None
    if s_item not in (200, 201) or item_id is None:
        fatal("create_item", s_item)

    s_patch, _, _ = req("PATCH", f"/items/{COLLECTION}/{item_id}", token=admin, body={"title": "patched100"})
    if s_patch not in (200, 201):
        fatal("patch_item", s_patch)
    out(create_low_user=s_user, create_item=s_item, patch_item=s_patch, fixture_mode=fixture_mode)

    # 7. Low login + CONTROL: direct item reads must not expose secret
    s_low, p_low, _ = req("POST", "/auth/login", body={"email": LOW_EMAIL, "password": LOW_PASSWORD})
    low = (data_of(p_low) or {}).get("access_token") if isinstance(data_of(p_low), dict) else None
    if s_low != 200 or not low:
        fatal("low_login", s_low)

    s_ctrl1, _, raw1 = req(
        "GET", f"/items/{COLLECTION}/{item_id}", token=low,
        params={"fields": "id,title,secret_note"},
    )
    s_ctrl2, _, raw2 = req(
        "GET", f"/items/{COLLECTION}/{item_id}", token=low,
        params={"fields": "id,title,status"},
    )
    control_secret_absent = (MARKER not in raw1) and (MARKER not in raw2)
    out(
        low_login=s_low,
        control_field_status=s_ctrl1, control_field_secret_absent=(MARKER not in raw1),
        control_row_status=s_ctrl2, control_secret_absent=control_secret_absent,
    )

    # 8. TEST: agent91 exact revisions query
    def fetch_revisions(token):
        return req(
            "GET", "/revisions", token=token,
            params={
                "filter[collection][_eq]": COLLECTION,
                "fields": "id,collection,item,activity,data,delta",
                "limit": -1,
            },
        )

    s_rev, p_rev, _ = fetch_revisions(low)
    rows = data_of(p_rev) if isinstance(data_of(p_rev), list) else []
    in_data = any(marker_in(r.get("data"), MARKER) for r in rows if isinstance(r, dict))
    in_delta = any(marker_in(r.get("delta"), MARKER) for r in rows if isinstance(r, dict))
    out(
        revisions_status=s_rev, revisions_count=len(rows),
        marker_in_data=in_data, marker_in_delta=in_delta,
        basic_leak=(in_data or in_delta),
    )

    # 9. Encrypt variant ONLY if basic leak confirmed (agent91 payload.ts path)
    enc_skipped = not (in_data or in_delta)
    if enc_skipped:
        out(enc_skipped=True, enc_reason="basic_not_confirmed")
        return

    s_f, _, _ = req(
        "POST", f"/fields/{COLLECTION}", token=admin,
        body={
            "field": "secret_enc",
            "type": "text",
            "schema": {"data_type": "text", "is_nullable": True},
            "meta": {"interface": "input", "special": ["encrypt"]},
        },
    )
    if s_f not in (200, 201):
        out(enc_skipped=True, enc_reason="field_create_failed", enc_field_status=s_f)
        return

    s_e1, _, _ = req("PATCH", f"/items/{COLLECTION}/{item_id}", token=admin, body={"secret_enc": ENC_MARKER})
    s_e2, _, _ = req("PATCH", f"/items/{COLLECTION}/{item_id}", token=admin, body={"title": "patched100b"})
    # Admin accountable read control for encrypt field (expect masked)
    s_ar, _, raw_ar = req(
        "GET", f"/items/{COLLECTION}/{item_id}", token=admin, params={"fields": "id,secret_enc"}
    )
    s_rev2, p_rev2, _ = fetch_revisions(low)
    rows2 = data_of(p_rev2) if isinstance(data_of(p_rev2), list) else []
    enc_in_data = any(marker_in(r.get("data"), ENC_MARKER) for r in rows2 if isinstance(r, dict))
    enc_in_delta = any(marker_in(r.get("delta"), ENC_MARKER) for r in rows2 if isinstance(r, dict))
    out(
        enc_skipped=False, enc_field_status=s_f, enc_set_patch_status=s_e1, enc_snapshot_patch_status=s_e2,
        enc_admin_read_status=s_ar, enc_absent_admin_read=(ENC_MARKER not in raw_ar),
        enc_revisions_status=s_rev2, enc_revisions_count=len(rows2),
        enc_marker_in_data=enc_in_data, enc_marker_in_delta=enc_in_delta,
    )


if __name__ == "__main__":
    main()
