"""Agent206 verification of agent196 plausible-1 (Mealie @ 4058f88).

Victim = h2_user (household B, same group as unique_user) owns locked,
non-public recipe ZZMARKER206. Attacker = unique_user (household A, same
group, different household, not owner). Attacker first tries PUT (locked ->
403 expected, proving can_update gate), then POST /api/shared/recipes with
far-future expiry (agent196 hypothesis: 201). Then unauthenticated GET
/api/recipes/shared/{token}. Prints booleans only; token values never printed
(sha256[:12] + len only).

Controls: owner mint works, cross-GROUP (g2_user) mint -> 404,
attacker list/delete owner token recorded (status only).
"""

import hashlib
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from tests.utils import api_routes
from tests.utils.fixture_schemas import TestUser

MARKER = "ZZMARKER206"


def _tok_meta(token_id) -> tuple[str, int]:
    s = str(token_id)
    return hashlib.sha256(s.encode()).hexdigest()[:12], len(s)


def _expires_far_future(resp_json) -> bool:
    try:
        exp = resp_json.get("expiresAt") or resp_json.get("expires_at")
        if not exp:
            return False
        dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.year >= 2098
    except Exception:
        return False


def test_agent206_locked_private_share_mint_cross_household(
    api_client: TestClient, unique_user: TestUser, h2_user: TestUser, g2_user: TestUser
):
    victim = h2_user  # household B, same group
    attacker = unique_user  # household A, same group, not owner
    recipe_name = f"{MARKER} Locked Secret Recipe"

    # --- Setup: victim creates recipe, locks it, public=False ---
    r = api_client.post(api_routes.recipes, json={"name": recipe_name}, headers=victim.token)
    assert r.status_code == 201, r.status_code
    slug = r.json()
    assert isinstance(slug, str) and slug

    r = api_client.get(api_routes.recipes_slug(slug), headers=victim.token)
    assert r.status_code == 200
    recipe = r.json()
    recipe_id = recipe["id"]
    recipe["settings"]["locked"] = True
    recipe["settings"]["public"] = False
    recipe["description"] = f"{MARKER} secret description"
    r = api_client.put(api_routes.recipes_slug(slug), json=recipe, headers=victim.token)
    assert r.status_code == 200, r.status_code

    r = api_client.get(api_routes.recipes_slug(slug), headers=victim.token)
    locked_ok = bool(r.status_code == 200 and r.json().get("settings", {}).get("locked") is True)
    public_false_ok = bool(r.status_code == 200 and r.json().get("settings", {}).get("public") is False)
    assert locked_ok and public_false_ok

    # --- Attacker PUT on locked recipe (can_update gate control) ---
    r_put = api_client.get(api_routes.recipes_slug(slug), headers=attacker.token)
    attacker_read_status = r_put.status_code
    attacker_put_403 = False
    if r_put.status_code == 200:
        payload = r_put.json()
        payload["description"] = "attacker overwrite attempt"
        r2 = api_client.put(api_routes.recipes_slug(slug), json=payload, headers=attacker.token)
        attacker_put_403 = r2.status_code == 403

    # --- Control: owner mint works ---
    r_owner = api_client.post(api_routes.shared_recipes, json={"recipeId": recipe_id}, headers=victim.token)
    owner_mint_201 = r_owner.status_code == 201
    owner_token_id = r_owner.json().get("id") if owner_mint_201 else None
    assert owner_mint_201

    # --- Control: cross-GROUP mint expect 404 ---
    r_g2 = api_client.post(api_routes.shared_recipes, json={"recipeId": recipe_id}, headers=g2_user.token)
    cross_group_status = r_g2.status_code

    # --- Attack: attacker (household A) mints far-future token for victim locked recipe ---
    r_atk = api_client.post(
        api_routes.shared_recipes,
        json={"recipeId": recipe_id, "expiresAt": "2099-01-01T00:00:00Z"},
        headers=attacker.token,
    )
    attacker_mint_status = r_atk.status_code
    attacker_mint_201 = attacker_mint_status == 201
    attacker_token_id = None
    attacker_far_future = False
    atk_hash, atk_len = "", 0
    if attacker_mint_201:
        try:
            body = r_atk.json()
            attacker_token_id = body.get("id")
            attacker_far_future = _expires_far_future(body)
        except Exception:
            attacker_token_id = None
    if attacker_token_id:
        atk_hash, atk_len = _tok_meta(attacker_token_id)

    # --- Unauthenticated fetch with attacker token ---
    unauth_status = 0
    marker_present = False
    if attacker_token_id:
        r_pub = api_client.get(api_routes.recipes_shared_token_id(str(attacker_token_id)))
        unauth_status = r_pub.status_code
        if unauth_status == 200:
            try:
                body = r_pub.json()
                marker_present = bool(
                    MARKER in str(body.get("name", "")) or MARKER in str(body.get("description", ""))
                )
            except Exception:
                marker_present = MARKER in r_pub.text

    # Unauthenticated sanity with owner token (control)
    owner_unauth_status = 0
    owner_marker_present = False
    if owner_token_id:
        r_pub2 = api_client.get(api_routes.recipes_shared_token_id(str(owner_token_id)))
        owner_unauth_status = r_pub2.status_code
        if owner_unauth_status == 200:
            owner_marker_present = MARKER in str(r_pub2.json().get("name", ""))

    # --- Attacker list tokens (record only) ---
    attacker_list_status = 0
    attacker_list_contains_owner = False
    attacker_list_contains_attacker = False
    r_list = api_client.get(
        api_routes.shared_recipes, params={"recipe_id": recipe_id}, headers=attacker.token
    )
    attacker_list_status = r_list.status_code
    if attacker_list_status == 200:
        try:
            ids = [str(x.get("id")) for x in r_list.json() if isinstance(x, dict)]
            attacker_list_contains_owner = str(owner_token_id) in ids if owner_token_id else False
            attacker_list_contains_attacker = str(attacker_token_id) in ids if attacker_token_id else False
        except Exception:
            pass

    # --- Attacker deletes owner token (record only, cheap) ---
    attacker_delete_owner_status = 0
    owner_token_after_status = 0
    if owner_token_id:
        r_del = api_client.delete(
            api_routes.shared_recipes_item_id(str(owner_token_id)), headers=attacker.token
        )
        attacker_delete_owner_status = r_del.status_code
        r_after = api_client.get(
            api_routes.shared_recipes_item_id(str(owner_token_id)), headers=victim.token
        )
        owner_token_after_status = r_after.status_code

    print(
        "AGENT206_RESULTS "
        f"locked={locked_ok} public_false={public_false_ok} "
        f"attacker_read_status={attacker_read_status} attacker_put_locked_403={attacker_put_403} "
        f"owner_mint_201={owner_mint_201} owner_unauth_status={owner_unauth_status} owner_marker={owner_marker_present} "
        f"cross_group_status={cross_group_status} "
        f"attacker_mint_status={attacker_mint_status} attacker_mint_201={attacker_mint_201} "
        f"attacker_token_present={bool(attacker_token_id)} attacker_far_future={attacker_far_future} "
        f"attacker_token_len={atk_len} attacker_token_hash12={atk_hash} "
        f"unauth_status={unauth_status} marker_present={marker_present} "
        f"attacker_list_status={attacker_list_status} list_contains_owner={attacker_list_contains_owner} "
        f"list_contains_attacker={attacker_list_contains_attacker} "
        f"attacker_delete_owner_status={attacker_delete_owner_status} owner_token_after_status={owner_token_after_status}",
        flush=True,
    )

    # Best-effort cleanup (tokens first if still present, then recipe)
    try:
        if attacker_token_id:
            api_client.delete(
                api_routes.shared_recipes_item_id(str(attacker_token_id)), headers=attacker.token
            )
    except Exception:
        pass

    # Controls asserted; attacker outcome recorded above (not asserted) so the
    # boolean line is emitted whether the hypothesis holds or is refuted.
    assert cross_group_status == 404
