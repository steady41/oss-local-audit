from __future__ import annotations

import json
import re

from hc.api.models import Check
from hc.test import BaseTestCase


def _result(*parts: str) -> None:
    # Booleans / statuses / counts only. Key values are never passed here.
    print("AGENT203_RESULTS " + " ".join(parts), flush=True)


def _extract_minted(response) -> str:
    """Return the freshly minted plaintext key from the create response.

    Primary source: template context ``new_key`` (accounts/views.py sets
    ctx["new_key"] = project.set_api_key()). Fallback: full hcw_ token in
    the rendered key-created modal. The value is only used in-memory for
    API calls; it is never printed or asserted on directly.
    """
    ctx = getattr(response, "context", None)
    if ctx is not None:
        try:
            value = ctx["new_key"]
        except Exception:
            value = None
        if isinstance(value, str) and value.startswith("hcw_") and len(value) == 32:
            return value
    body = response.content.decode("utf-8", errors="ignore")
    m = re.search(r"hcw_[A-Za-z0-9]{28}", body)
    return m.group(0) if m else ""


class KeysAgent203TestCase(BaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.settings_url = f"/projects/{self.project.code}/settings/"
        self.alice_check = Check.objects.create(
            project=self.project, name="ZZMARKER203"
        )
        self.bob_check = Check.objects.create(
            project=self.bobs_project, name="BOBOWN203"
        )

    # -- main flow -------------------------------------------------------
    def test_regular_member_mints_key_survives_downgrade_and_removal(self) -> None:
        self.assertEqual(self.bobs_membership.role, "w")
        self.assertEqual(self.project.owner, self.alice)

        # Bob (REGULAR, role=w) mints a project API key on Alice's project.
        self.client.login(username="bob@example.org", password="password")
        r = self.client.post(self.settings_url, {"create_key": "api_key"})
        minted = _extract_minted(r)
        self.project.refresh_from_db()
        db_len = len(self.project.api_key)
        _result(
            f"create_status={r.status_code}",
            f"create_200={r.status_code == 200}",
            f"db_key_len={db_len}",
            f"db_key_len_73={db_len == 73}",
            f"key_found={bool(minted)}",
            f"key_len_32={len(minted) == 32}",
            f"key_prefix_hcw={minted.startswith('hcw_')}",
        )
        self.client.logout()

        # Use minted key: API v3 list (Alice project only) + ping + pings list.
        lst = self.client.get("/api/v3/checks/", HTTP_X_API_KEY=minted)
        try:
            names = [c.get("name") for c in lst.json().get("checks", [])]
        except Exception:
            names = []
        ping = self.client.get(f"/ping/{self.alice_check.code}/")
        pings = self.client.get(
            f"/api/v3/checks/{self.alice_check.code}/pings/",
            HTTP_X_API_KEY=minted,
        )
        try:
            pings_count = len(pings.json().get("pings", []))
        except Exception:
            pings_count = -1
        _result(
            f"list_status_before={lst.status_code}",
            f"list_contains_alice_check={'ZZMARKER203' in names}",
            f"list_excludes_bob_check={'BOBOWN203' not in names}",
            f"list_check_count={len(names)}",
            f"ping_status_before={ping.status_code}",
            f"pings_status_before={pings.status_code}",
            f"pings_count_before={pings_count}",
        )

        # Owner downgrades Bob to readonly (no role-edit view exists;
        # upstream tests simulate this with role="r" saved directly).
        self.bobs_membership.role = "r"
        self.bobs_membership.save()

        # Bob (now readonly) tries to revoke via web: rw gate should deny.
        self.client.login(username="bob@example.org", password="password")
        revoke = self.client.post(self.settings_url, {"revoke_key": "api_key"})
        self.client.logout()
        self.project.refresh_from_db()
        key_still_present = len(self.project.api_key) == 73
        _result(
            f"role_after_downgrade={self.bobs_membership.role}",
            f"revoke_after_downgrade_status={revoke.status_code}",
            f"revoke_after_downgrade_403={revoke.status_code == 403}",
            f"db_key_still_present_after_revoke_attempt={key_still_present}",
        )

        # Minted key still authenticates API v3 after downgrade.
        lst2 = self.client.get("/api/v3/checks/", HTTP_X_API_KEY=minted)
        try:
            names2 = [c.get("name") for c in lst2.json().get("checks", [])]
        except Exception:
            names2 = []
        pings2 = self.client.get(
            f"/api/v3/checks/{self.alice_check.code}/pings/",
            HTTP_X_API_KEY=minted,
        )
        created = self.client.post(
            "/api/v3/checks/",
            json.dumps({"name": "ZZCREATED203"}),
            content_type="application/json",
            HTTP_X_API_KEY=minted,
        )
        created_in_alice = Check.objects.filter(
            project=self.project, name="ZZCREATED203"
        ).exists()
        _result(
            f"list_status_after_downgrade={lst2.status_code}",
            f"list_after_downgrade_200={lst2.status_code == 200}",
            f"list_after_downgrade_contains_alice={'ZZMARKER203' in names2}",
            f"pings_status_after_downgrade={pings2.status_code}",
            f"pings_after_downgrade_200={pings2.status_code == 200}",
            f"api_create_status_after_downgrade={created.status_code}",
            f"api_created_in_alice_project={created_in_alice}",
        )

        # Owner removes Bob entirely; minted key still authenticates.
        self.bobs_membership.delete()
        lst3 = self.client.get("/api/v3/checks/", HTTP_X_API_KEY=minted)
        pings3 = self.client.get(
            f"/api/v3/checks/{self.alice_check.code}/pings/",
            HTTP_X_API_KEY=minted,
        )
        self.client.login(username="bob@example.org", password="password")
        revoke_removed = self.client.post(
            self.settings_url, {"revoke_key": "api_key"}
        )
        self.client.logout()
        _result(
            f"list_status_after_removal={lst3.status_code}",
            f"list_after_removal_200={lst3.status_code == 200}",
            f"pings_status_after_removal={pings3.status_code}",
            f"pings_after_removal_200={pings3.status_code == 200}",
            f"bob_revoke_after_removal_status={revoke_removed.status_code}",
        )

        # Deferred assertions (booleans/status only, no key material).
        self.assertEqual(r.status_code, 200)
        self.assertTrue(bool(minted))
        self.assertEqual(len(minted), 32)
        self.assertEqual(db_len, 73)
        self.assertEqual(lst.status_code, 200)
        self.assertIn("ZZMARKER203", names)
        self.assertNotIn("BOBOWN203", names)
        self.assertEqual(ping.status_code, 200)
        self.assertEqual(pings.status_code, 200)
        self.assertGreaterEqual(pings_count, 1)
        self.assertEqual(revoke.status_code, 403)
        self.assertTrue(key_still_present)
        self.assertEqual(lst2.status_code, 200)
        self.assertIn("ZZMARKER203", names2)
        self.assertEqual(pings2.status_code, 200)
        self.assertIn(created.status_code, (200, 201))
        self.assertTrue(created_in_alice)
        self.assertEqual(lst3.status_code, 200)
        self.assertEqual(pings3.status_code, 200)
        self.assertEqual(revoke_removed.status_code, 404)

    # -- Bob (still REGULAR) revokes his own minted key ------------------
    def test_regular_member_revokes_own_minted_key(self) -> None:
        self.client.login(username="bob@example.org", password="password")
        r = self.client.post(self.settings_url, {"create_key": "api_key"})
        minted = _extract_minted(r)
        self.client.logout()

        lst = self.client.get("/api/v3/checks/", HTTP_X_API_KEY=minted)

        self.client.login(username="bob@example.org", password="password")
        revoke = self.client.post(self.settings_url, {"revoke_key": "api_key"})
        self.client.logout()
        self.project.refresh_from_db()
        db_empty = self.project.api_key == ""

        lst_after = self.client.get("/api/v3/checks/", HTTP_X_API_KEY=minted)
        _result(
            f"selfrevoke_create_status={r.status_code}",
            f"selfrevoke_list_before_status={lst.status_code}",
            f"selfrevoke_revoke_status={revoke.status_code}",
            f"selfrevoke_revoke_200={revoke.status_code == 200}",
            f"selfrevoke_db_key_empty={db_empty}",
            f"selfrevoke_list_after_status={lst_after.status_code}",
            f"selfrevoke_list_after_401={lst_after.status_code == 401}",
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(bool(minted))
        self.assertEqual(lst.status_code, 200)
        # Bob is still REGULAR (rw) here, so web revoke is allowed:
        self.assertEqual(self.bobs_membership.role, "w")
        self.assertEqual(revoke.status_code, 200)
        self.assertTrue(db_empty)
        self.assertEqual(lst_after.status_code, 401)

    # -- controls ---------------------------------------------------------
    def test_readonly_member_create_and_revoke_denied(self) -> None:
        self.bobs_membership.role = "r"
        self.bobs_membership.save()
        before = self.project.api_key

        self.client.login(username="bob@example.org", password="password")
        r_create = self.client.post(
            self.settings_url, {"create_key": "api_key"}
        )
        r_revoke = self.client.post(
            self.settings_url, {"revoke_key": "api_key"}
        )
        self.project.refresh_from_db()
        unchanged = self.project.api_key == before
        _result(
            f"readonly_create_status={r_create.status_code}",
            f"readonly_create_403={r_create.status_code == 403}",
            f"readonly_revoke_status={r_revoke.status_code}",
            f"readonly_revoke_403={r_revoke.status_code == 403}",
            f"readonly_db_key_unchanged={unchanged}",
        )
        self.assertEqual(r_create.status_code, 403)
        self.assertEqual(r_revoke.status_code, 403)
        self.assertTrue(unchanged)

    def test_nonmember_create_denied(self) -> None:
        before = self.project.api_key
        self.client.login(username="charlie@example.org", password="password")
        r = self.client.post(self.settings_url, {"create_key": "api_key"})
        self.project.refresh_from_db()
        unchanged = self.project.api_key == before
        _result(
            f"nonmember_create_status={r.status_code}",
            f"nonmember_create_404={r.status_code == 404}",
            f"nonmember_db_key_unchanged={unchanged}",
        )
        self.assertEqual(r.status_code, 404)
        self.assertTrue(unchanged)
