from __future__ import annotations

from hc.api.models import Check
from hc.test import BaseTestCase


class TransferAgent201TestCase(BaseTestCase):
    def test_agent201_regular_member_steals_check_persists_after_removal(self) -> None:
        # Fixture from BaseTestCase (hc/test.py):
        # - Alice (alice@example.org) owns self.project
        # - Bob (bob@example.org) is REGULAR (role="w") member of Alice's
        #   project via self.bobs_membership, and owns self.bobs_project
        self.assertEqual(self.bobs_membership.role, "w")
        self.assertEqual(self.bobs_project.owner, self.bob)
        self.assertEqual(self.project.owner, self.alice)

        check = Check.objects.create(project=self.project, name="ZZMARKER201")
        transfer_url = f"/checks/{check.code}/transfer/"
        details_url = f"/checks/{check.code}/details/"

        # Bob (REGULAR rw in Alice project) transfers Alice's check
        # into Bob's own project: POST /checks/<code>/transfer/
        self.client.login(username="bob@example.org", password="password")
        r = self.client.post(transfer_url, {"project": self.bobs_project.code})

        check.refresh_from_db()
        transfer_status = r.status_code
        db_bent_to_bob = check.project_id == self.bobs_project.id
        print(
            "AGENT201_RESULTS "
            f"transfer_status={transfer_status} "
            f"db_project_is_bob_project={db_bent_to_bob}",
            flush=True,
        )
        self.assertEqual(transfer_status, 302)
        self.assertTrue(db_bent_to_bob)
        self.assertEqual(check.project, self.bobs_project)

        # Owner removes Bob from Alice's project (membership row deleted)
        self.bobs_membership.delete()

        # Bob still sees the (now his) check in his own project
        r2 = self.client.get(details_url)
        body = r2.content.decode("utf-8", errors="ignore")
        details_200 = r2.status_code == 200
        marker_visible = "ZZMARKER201" in body
        print(
            "AGENT201_RESULTS "
            f"after_removal_details_status={r2.status_code} "
            f"after_removal_details_200={details_200} "
            f"marker_visible={marker_visible}",
            flush=True,
        )
        self.assertEqual(r2.status_code, 200)
        self.assertContains(r2, "ZZMARKER201")
