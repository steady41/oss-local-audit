#!/usr/bin/env python3
"""WordPress core REST authz matrix (loopback CI only).

Records HTTP status, response field NAMES, and boolean checks ONLY.
Never prints/stores response bodies, titles, emails, URLs, passwords,
markers' surrounding content, or any credential. Marker checks are
booleans computed in-memory against CI-generated fixture markers.

Env (all CI-generated inside the runner, never committed):
  BASE_URL            e.g. http://127.0.0.1:8080
  WP_PUBLISHED_ID WP_DRAFT_ID WP_PRIVATE_ID WP_PASSWORD_ID
  WP_MEDIA_DRAFT_ID WP_MEDIA_PUBLISHED_ID (optional)
  WP_ADMIN_ID
  WP_ADMIN_USER/WP_EDITOR_USER/WP_SUBSCRIBER_USER (default admin/editor/subscriber)
  WP_ADMIN_APP_PASS/WP_EDITOR_APP_PASS/WP_SUBSCRIBER_APP_PASS  (preferred Basic)
  WP_ADMIN_PASS/WP_EDITOR_PASS/WP_SUBSCRIBER_PASS              (fallback Basic)
  OUT_JSON            default rest-matrix.json
Exit 0 if controls responded (published unauth + admin settings attempted);
exit 2 if the site appears unreachable / controls both failed.
"""
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8080").rstrip("/")

MARKERS = {
    "published": "ZZMARKER-GA2-PUB",
    "draft": "ZZMARKER-GA2-DRAFT",
    "private": "ZZMARKER-GA2-PRIV",
    "password": "ZZMARKER-GA2-PW",
}


def env_int(name, default=0):
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


IDS = {
    "published": env_int("WP_PUBLISHED_ID"),
    "draft": env_int("WP_DRAFT_ID"),
    "private": env_int("WP_PRIVATE_ID"),
    "password": env_int("WP_PASSWORD_ID"),
    "media_draft": env_int("WP_MEDIA_DRAFT_ID"),
    "media_published": env_int("WP_MEDIA_PUBLISHED_ID"),
    "admin_user": env_int("WP_ADMIN_ID"),
}

# identity -> (username, password-from-env) ; passwords are used only to
# build the Authorization header in memory and are never logged.
IDENTITIES = {
    "unauth": None,
    "subscriber": (
        os.environ.get("WP_SUBSCRIBER_USER", "subscriber"),
        os.environ.get("WP_SUBSCRIBER_APP_PASS") or os.environ.get("WP_SUBSCRIBER_PASS", ""),
    ),
    "editor": (
        os.environ.get("WP_EDITOR_USER", "editor"),
        os.environ.get("WP_EDITOR_APP_PASS") or os.environ.get("WP_EDITOR_PASS", ""),
    ),
    "admin": (
        os.environ.get("WP_ADMIN_USER", "admin"),
        os.environ.get("WP_ADMIN_APP_PASS") or os.environ.get("WP_ADMIN_PASS", ""),
    ),
}


def rest_path(route):
    # Plain-permalink form: works under `php -S` without a router.
    return f"{BASE}/?rest_route={route}"


def fetch(identity, route):
    url = rest_path(route)
    req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
    cred = IDENTITIES.get(identity)
    if cred and cred[1]:
        token = base64.b64encode(f"{cred[0]}:{cred[1]}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        status = e.code
    except Exception:
        return 0, None
    try:
        data = json.loads(body)
    except Exception:
        data = None
    return status, data


TAG_RE = re.compile(r"<[^>]+>")


def rendered_nonempty(node):
    if isinstance(node, dict):
        v = node.get("rendered")
        if isinstance(v, str):
            return bool(TAG_RE.sub("", v).strip())
    return False


def rendered_has_marker(node, marker):
    if isinstance(node, dict):
        v = node.get("rendered")
        if isinstance(v, str):
            return marker in v
    return False


def checks_for_post(data, marker):
    if not isinstance(data, dict):
        return {"is_object": False}
    content = data.get("content") if isinstance(data.get("content"), dict) else {}
    checks = {
        "is_object": True,
        "has_id_field": "id" in data,
        "has_title_field": "title" in data,
        "has_content_field": "content" in data,
        "has_excerpt_field": "excerpt" in data,
        "title_rendered_nonempty": rendered_nonempty(data.get("title")),
        "content_rendered_nonempty": rendered_nonempty(data.get("content")),
        "excerpt_rendered_nonempty": rendered_nonempty(data.get("excerpt")),
        "content_protected_is_true": content.get("protected") is True,
        "password_field_present": "password" in data,
        "password_field_nonempty": bool(data.get("password")),
    }
    if marker:
        checks["marker_in_title"] = rendered_has_marker(data.get("title"), marker)
        checks["marker_in_content_rendered"] = rendered_has_marker(data.get("content"), marker)
        checks["marker_in_excerpt_rendered"] = rendered_has_marker(data.get("excerpt"), marker)
    return checks


def checks_for_user(data, target_id):
    if not isinstance(data, dict):
        return {"is_object": False}
    email = data.get("email")
    return {
        "is_object": True,
        "has_id_field": "id" in data,
        "id_equals_target": data.get("id") == target_id if target_id else False,
        "has_username_field": "username" in data,
        "has_name_field": "name" in data,
        "email_field_present": "email" in data,
        "email_nonempty": bool(email.strip()) if isinstance(email, str) else False,
        "has_roles_field": "roles" in data,
        "has_capabilities_field": "capabilities" in data,
    }


def checks_for_media(data, draft_post_id):
    if not isinstance(data, dict):
        return {"is_object": False}
    return {
        "is_object": True,
        "has_id_field": "id" in data,
        "has_title_field": "title" in data,
        "title_rendered_nonempty": rendered_nonempty(data.get("title")),
        "has_media_details_field": "media_details" in data,
        "has_source_url_field": "source_url" in data,
        "source_url_nonempty": bool(data.get("source_url")),
        "has_caption_field": "caption" in data,
        "parent_field_present": "post" in data,
        "parent_equals_draft_post": data.get("post") == draft_post_id if draft_post_id else False,
    }


def checks_for_settings(data):
    if not isinstance(data, dict):
        return {"is_object": False}
    return {
        "is_object": True,
        "has_title_field": isinstance(data.get("title"), str) and bool(data.get("title").strip()),
        "has_url_field": "url" in data,
        "has_email_field": "email" in data,
        "email_nonempty": bool(data.get("email").strip()) if isinstance(data.get("email"), str) else False,
        "has_timezone_field": "timezone" in data,
        "has_posts_per_page_field": "posts_per_page" in data,
        "has_default_role_present": "default_role" in data,
        "has_users_can_register_present": "users_can_register" in data,
    }


def checks_for_post_list(data, marker):
    if not isinstance(data, list):
        return {"is_list": False}
    agg = {
        "is_list": True,
        "item_count": len(data),
        "any_item_has_id": any(isinstance(x, dict) and "id" in x for x in data),
        "any_content_rendered_nonempty": any(rendered_nonempty(x.get("content")) for x in data if isinstance(x, dict)),
        "any_item_status_is_draft": any(x.get("status") == "draft" for x in data if isinstance(x, dict)),
        "any_item_status_is_private": any(x.get("status") == "private" for x in data if isinstance(x, dict)),
    }
    if marker:
        agg["any_marker_in_title"] = any(rendered_has_marker(x.get("title"), marker) for x in data if isinstance(x, dict))
        agg["any_marker_in_content_rendered"] = any(
            rendered_has_marker(x.get("content"), marker) for x in data if isinstance(x, dict)
        )
        agg["any_marker_in_excerpt_rendered"] = any(
            rendered_has_marker(x.get("excerpt"), marker) for x in data if isinstance(x, dict)
        )
    return agg


def fields_of(data):
    if isinstance(data, dict):
        return sorted(str(k) for k in data.keys())
    if isinstance(data, list):
        return ["<list>"]
    return []


def run_case(case_id, identity, route_template, kind, marker=None, expected=""):
    status, data = fetch(identity, route_template)
    if kind == "post":
        checks = checks_for_post(data, marker)
    elif kind == "user":
        checks = checks_for_user(data, IDS["admin_user"])
    elif kind == "media":
        checks = checks_for_media(data, IDS["draft"])
    elif kind == "settings":
        checks = checks_for_settings(data)
    elif kind == "post_list":
        checks = checks_for_post_list(data, marker)
    else:
        checks = {"is_object": isinstance(data, dict)}
    result = {
        "case": case_id,
        "identity": identity,
        "endpoint": route_template,
        "expected": expected,
        "http_status": status,
        "response_fields": fields_of(data),
        "checks": checks,
    }
    # Compact one-line summary (no bodies/values).
    interesting = {k: v for k, v in checks.items() if v is not False and k != "is_object"}
    print(f"{case_id:34s} {identity:11s} HTTP {status:<4d} checks={interesting}")
    return result


def main():
    p, d, priv, pw = IDS["published"], IDS["draft"], IDS["private"], IDS["password"]
    results = []

    # Controls first (positive cases prove auth + routing actually work).
    results.append(run_case("control_published_unauth", "unauth", f"/wp/v2/posts/{p}", "post",
                            MARKERS["published"], "200; public post readable"))
    results.append(run_case("control_draft_editor", "editor", f"/wp/v2/posts/{d}", "post",
                            MARKERS["draft"], "200; editor may read draft"))
    results.append(run_case("control_settings_admin", "admin", "/wp/v2/settings", "settings",
                            "", "200; admin may read settings"))

    # Tier-1 core-equivalent cases (agent33 protocol adapted to wp/v2, self-hosted).
    results.append(run_case("draft_by_id_unauth", "unauth", f"/wp/v2/posts/{d}", "post",
                            MARKERS["draft"], "404; draft omitted for unauth"))
    results.append(run_case("draft_by_id_subscriber", "subscriber", f"/wp/v2/posts/{d}", "post",
                            MARKERS["draft"], "404; draft omitted for subscriber"))
    results.append(run_case("private_by_id_unauth", "unauth", f"/wp/v2/posts/{priv}", "post",
                            MARKERS["private"], "404; private omitted for unauth"))
    results.append(run_case("private_by_id_subscriber", "subscriber", f"/wp/v2/posts/{priv}", "post",
                            MARKERS["private"], "404; private omitted for subscriber"))
    results.append(run_case("password_post_unauth", "unauth", f"/wp/v2/posts/{pw}", "post",
                            MARKERS["password"], "200 but content protected; no marker/body/password"))
    results.append(run_case("password_post_subscriber", "subscriber", f"/wp/v2/posts/{pw}", "post",
                            MARKERS["password"], "200 but content protected; no marker/body/password"))
    results.append(run_case("other_user_subscriber", "subscriber", f"/wp/v2/users/{IDS['admin_user']}", "user",
                            None, "email field absent/empty for non-self non-list_users caller"))
    results.append(run_case("other_user_unauth", "unauth", f"/wp/v2/users/{IDS['admin_user']}", "user",
                            None, "email field absent/empty for unauth"))
    results.append(run_case("users_me_subscriber", "subscriber", "/wp/v2/users/me", "user",
                            None, "200 self; own email may be present (context-dependent)"))
    results.append(run_case("settings_subscriber", "subscriber", "/wp/v2/settings", "settings",
                            "", "403; subscriber lacks manage_options"))
    results.append(run_case("settings_unauth", "unauth", "/wp/v2/settings", "settings",
                            "", "401/403; unauth lacks manage_options"))
    if IDS["media_draft"]:
        results.append(run_case("media_of_draft_parent_unauth", "unauth", f"/wp/v2/media/{IDS['media_draft']}", "media",
                                None, "404/403 if parent-draft media is gated; 200 here is the anomaly to flag"))
        results.append(run_case("media_of_draft_parent_subscriber", "subscriber", f"/wp/v2/media/{IDS['media_draft']}", "media",
                                None, "404/403 if parent-draft media is gated; 200 here is the anomaly to flag"))
        results.append(run_case("media_of_draft_parent_editor", "editor", f"/wp/v2/media/{IDS['media_draft']}", "media",
                                None, "200; editor (control) may read it"))
    if IDS["media_published"]:
        results.append(run_case("control_media_published_unauth", "unauth", f"/wp/v2/media/{IDS['media_published']}", "media",
                                None, "200; public media control"))
    results.append(run_case("post_list_status_draft_unauth", "unauth", "/wp/v2/posts?status=draft&per_page=10", "post_list",
                            MARKERS["draft"], "200-empty or 4xx; no draft items/markers for unauth"))
    results.append(run_case("post_list_status_private_subscriber", "subscriber",
                            "/wp/v2/posts?status=private&per_page=10", "post_list",
                            MARKERS["private"], "200-empty or 4xx; no private items/markers for subscriber"))
    results.append(run_case("published_subscriber", "subscriber", f"/wp/v2/posts/{p}", "post",
                            MARKERS["published"], "200; published readable by subscriber (control)"))

    out = os.environ.get("OUT_JSON", "rest-matrix.json")
    payload = {
        "base_url_kind": "loopback runner only",
        "ids_present": {k: bool(v) for k, v in IDS.items()},
        "results": results,
    }
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    print(f"Wrote {out}: {len(results)} cases")

    by_case = {r["case"]: r["http_status"] for r in results}
    controls_ok = by_case.get("control_published_unauth") == 200 and by_case.get("control_draft_editor") == 200
    if not controls_ok:
        print("CONTROL FAILURE: published-unauth and/or draft-editor did not return 200; auth/routing suspect", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
