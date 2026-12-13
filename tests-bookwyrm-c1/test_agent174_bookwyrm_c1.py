"""Agent174 BOOKWYRM C1 verify: user-import retry POST owner check.

Adapted from upstream bookwyrm/tests/views/imports/test_user_import.py
(patch BookwyrmImportJob.start_job, create_user pattern) and
test_import_troubleshoot.py (retry-job assertions).
Prints booleans / status codes only; never file content or names.
"""

from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import TestCase

from bookwyrm import models


class Agent174BookwyrmC1(TestCase):
    """C1: POST /user-import/<victim_job_id>/failed/ as other auth user."""

    @classmethod
    def setUpTestData(cls):
        cls.site = models.SiteSettings.get()
        with (
            patch("bookwyrm.suggested_users.rerank_suggestions_task.delay"),
            patch("bookwyrm.activitystreams.populate_stream_task.delay"),
            patch("bookwyrm.lists_stream.populate_lists_task.delay"),
        ):
            cls.victim = models.User.objects.create_user(
                "victim174",
                "victim174@example.com",
                "password",
                local=True,
                localname="victim174",
            )
            cls.attacker = models.User.objects.create_user(
                "attacker174",
                "attacker174@example.com",
                "password",
                local=True,
                localname="attacker174",
            )

    def _make_victim_job(self):
        return models.BookwyrmImportJob.objects.create(
            user=self.victim,
            archive_file=ContentFile(
                b"PK\x03\x04dummy-agent174", name="victim-archive.tar.gz"
            ),
            required=["include_books"],
            status="failed",
        )

    def test_c1_matrix(self):
        victim_job = self._make_victim_job()
        victim_job.refresh_from_db()
        victim_archive_name = victim_job.archive_file.name or ""
        url = f"/user-import/{victim_job.id}/failed/"

        results = {}
        results["victim_has_archive"] = bool(victim_archive_name)

        # --- Attacker POST (other authenticated user, follow off) ---
        self.client.force_login(self.attacker)
        before_attacker = models.BookwyrmImportJob.objects.count()
        with patch(
            "bookwyrm.models.bookwyrm_import_job.BookwyrmImportJob.start_job"
        ):
            resp_attacker = self.client.post(url, follow=False)
        results["attacker_post_status"] = int(resp_attacker.status_code)
        results["attacker_post_redirect"] = resp_attacker.status_code == 302

        attacker_new = (
            models.BookwyrmImportJob.objects.exclude(id=victim_job.id)
            .filter(user=self.attacker)
            .order_by("id")
            .last()
        )
        results["attacker_job_created"] = bool(
            attacker_new and models.BookwyrmImportJob.objects.count() > before_attacker
        )
        results["attacker_job_user_is_attacker"] = bool(
            attacker_new and attacker_new.user_id == self.attacker.id
        )
        results["attacker_archive_present"] = bool(
            attacker_new and attacker_new.archive_file.name
        )
        results["attacker_archive_eq_victim"] = bool(
            attacker_new
            and (attacker_new.archive_file.name or "") == victim_archive_name
        )
        results["attacker_retry_flag"] = bool(attacker_new and attacker_new.retry)

        # --- Control: GET same URL as attacker (owner check exists) ---
        resp_get = self.client.get(url, follow=False)
        results["attacker_get_status"] = int(resp_get.status_code)
        results["attacker_get_403"] = resp_get.status_code == 403

        # --- Control: owner POST own job retry works ---
        self.client.force_login(self.victim)
        before_owner = models.BookwyrmImportJob.objects.count()
        with patch(
            "bookwyrm.models.bookwyrm_import_job.BookwyrmImportJob.start_job"
        ):
            resp_owner = self.client.post(url, follow=False)
        results["owner_post_status"] = int(resp_owner.status_code)
        results["owner_post_redirect"] = resp_owner.status_code == 302
        owner_new = (
            models.BookwyrmImportJob.objects.exclude(id=victim_job.id)
            .filter(user=self.victim)
            .order_by("id")
            .last()
        )
        results["owner_job_created"] = bool(
            owner_new and models.BookwyrmImportJob.objects.count() > before_owner
        )
        results["owner_job_user_is_owner"] = bool(
            owner_new and owner_new.user_id == self.victim.id
        )
        results["owner_archive_eq_victim"] = bool(
            owner_new
            and (owner_new.archive_file.name or "") == victim_archive_name
        )

        # --- Control: anon POST expect login redirect ---
        self.client.logout()
        before_anon = models.BookwyrmImportJob.objects.count()
        with patch(
            "bookwyrm.models.bookwyrm_import_job.BookwyrmImportJob.start_job"
        ):
            resp_anon = self.client.post(url, follow=False)
        results["anon_post_status"] = int(resp_anon.status_code)
        results["anon_post_redirect"] = resp_anon.status_code == 302
        results["anon_redirect_to_login"] = bool(
            resp_anon.status_code == 302 and "login" in (resp_anon.url or "")
        )
        results["anon_no_new_job"] = (
            models.BookwyrmImportJob.objects.count() == before_anon
        )

        print("AGENT174_RESULTS " + " ".join(f"{k}={v}" for k, v in results.items()))

        # Green CI == vulnerability confirmed + controls behave as upstream intends.
        self.assertTrue(results["victim_has_archive"])
        self.assertTrue(results["attacker_post_redirect"])
        self.assertTrue(results["attacker_job_created"])
        self.assertTrue(results["attacker_job_user_is_attacker"])
        self.assertTrue(results["attacker_archive_eq_victim"])
        self.assertTrue(results["attacker_retry_flag"])
        self.assertTrue(results["attacker_get_403"])
        self.assertTrue(results["owner_post_redirect"])
        self.assertTrue(results["owner_job_created"])
        self.assertTrue(results["owner_job_user_is_owner"])
        self.assertTrue(results["anon_redirect_to_login"])
        self.assertTrue(results["anon_no_new_job"])
