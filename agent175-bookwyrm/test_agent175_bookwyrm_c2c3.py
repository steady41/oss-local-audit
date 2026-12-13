"""Agent175 BookWyrm C2/C3 runtime verify (booleans/status only).

Adapted from bookwyrm/tests/views/imports/test_import_troubleshoot.py and
test_import_review.py @ 99ffe50: RequestFactory, patch celery task delays,
create users with stream-task patches.

C2: victim ImportJob with failed ImportItem whose data contains marker
ZZMARKER175; attacker POSTs ImportTroubleshoot (route
/import/<job_id>/failed/ per urls.py). Records whether a new attacker-owned
job was created and whether its items contain the marker (bool only).
Control: attacker GET same view expects owner check denial.

C3: victim ImportJob with pending items (book_guess set); attacker POSTs
approve_import_item / delete_import_item (routes
/import/<job>/review/<item>/approve|delete/). Records status codes and DB
booleans only. Control: victim approves a separate own item.
"""

import json
from collections import namedtuple
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.test.client import RequestFactory

from bookwyrm import models, views

MARKER = "ZZMARKER175"


def _record(payload):
    line = "AGENT175_RESULTS " + json.dumps(payload, sort_keys=True)
    print(line, flush=True)
    try:
        with open("agent175_results.txt", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


class Agent175BookwyrmC2C3Tests(TestCase):
    """agent170 C2 (CSV import retry) + C3 (import approve/delete)."""

    @classmethod
    def setUpTestData(cls):
        """basic users and a guessed book, mirrors upstream import tests"""
        with (
            patch("bookwyrm.suggested_users.rerank_suggestions_task.delay"),
            patch("bookwyrm.activitystreams.populate_stream_task.delay"),
            patch("bookwyrm.lists_stream.populate_lists_task.delay"),
        ):
            cls.victim = models.User.objects.create_user(
                "victim175@local.com",
                "victim175@victim.mouse",
                "password",
                local=True,
                localname="victim175",
            )
            cls.attacker = models.User.objects.create_user(
                "attacker175@local.com",
                "attacker175@attacker.mouse",
                "password",
                local=True,
                localname="attacker175",
            )
        work = models.Work.objects.create(title="Agent175 Test Work")
        cls.book = models.Edition.objects.create(
            title="Agent175 Example Edition",
            remote_id="https://example.com/book/agent175-1",
            parent_work=work,
        )

    def setUp(self):
        self.factory = RequestFactory()

    def test_c2_csv_import_retry_cross_user(self):
        """attacker POST retry on victim job copies failed item data"""
        results = {"c2_victim_neq_attacker": self.victim.id != self.attacker.id}
        victim_job = models.ImportJob.objects.create(
            user=self.victim, privacy="unlisted", mappings={}
        )
        models.ImportItem.objects.create(
            job=victim_job,
            index=0,
            data={"title": MARKER},
            normalized_data={},
            fail_reason="no match",
        )
        view = views.ImportTroubleshoot.as_view()

        # control: GET as attacker -> owner check should deny
        results["c2_get_attacker_denied"] = False
        results["c2_get_attacker_other_exception"] = False
        results["c2_get_attacker_status"] = 0
        try:
            req = self.factory.get("")
            req.user = self.attacker
            resp = view(req, victim_job.id)
            results["c2_get_attacker_status"] = resp.status_code
        except PermissionDenied:
            results["c2_get_attacker_denied"] = True
            results["c2_get_attacker_status"] = 403
        except Exception:
            results["c2_get_attacker_other_exception"] = True

        # attacker POST retry endpoint
        results["c2_post_attacker_other_exception"] = False
        results["c2_post_attacker_status"] = 0
        before = models.ImportJob.objects.count()
        MockTask = namedtuple("Task", ("id"))
        try:
            req = self.factory.post("")
            req.user = self.attacker
            with patch(
                "bookwyrm.models.import_job.start_import_task.delay"
            ) as mock:
                mock.return_value = MockTask(123)
                resp = view(req, victim_job.id)
            results["c2_post_attacker_status"] = resp.status_code
        except Exception:
            results["c2_post_attacker_other_exception"] = True

        created = models.ImportJob.objects.count() == before + 1
        results["c2_new_job_created"] = created
        results["c2_new_job_user_is_attacker"] = False
        results["c2_new_job_user_is_victim"] = False
        results["c2_new_job_items_count"] = 0
        results["c2_marker_in_new_job_items"] = False
        if created:
            new_job = models.ImportJob.objects.order_by("id").last()
            results["c2_new_job_user_is_attacker"] = new_job.user_id == self.attacker.id
            results["c2_new_job_user_is_victim"] = new_job.user_id == self.victim.id
            results["c2_new_job_items_count"] = new_job.items.count()
            results["c2_marker_in_new_job_items"] = any(
                MARKER in str(item.data) for item in new_job.items.all()
            )
        _record(results)

    def test_c3_import_approve_delete_cross_user(self):
        """attacker approve/delete on victim manual-review items"""
        results = {"c3_victim_neq_attacker": self.victim.id != self.attacker.id}
        victim_job = models.ImportJob.objects.create(user=self.victim, mappings={})

        def _pending_item(index):
            return models.ImportItem.objects.create(
                index=index,
                job=victim_job,
                book_guess=self.book,
                fail_reason="no match",
                data={},
                normalized_data={},
            )

        approve_item = _pending_item(0)
        delete_item = _pending_item(1)
        owner_item = _pending_item(2)

        # attacker approve victim item
        results["c3_attacker_approve_other_exception"] = False
        results["c3_attacker_approve_status"] = 0
        results["c3_attacker_approve_book_set"] = False
        results["c3_attacker_approve_guess_cleared"] = False
        results["c3_attacker_approve_fail_cleared"] = False
        try:
            req = self.factory.post("")
            req.user = self.attacker
            with patch(
                "bookwyrm.models.import_job.import_item_task.delay"
            ) as mock:
                resp = views.approve_import_item(req, victim_job.id, approve_item.id)
                results["c3_attacker_approve_task_called"] = mock.call_count == 1
            results["c3_attacker_approve_status"] = resp.status_code
        except Exception:
            results["c3_attacker_approve_other_exception"] = True
            results["c3_attacker_approve_task_called"] = False
        approve_item.refresh_from_db()
        results["c3_attacker_approve_book_set"] = approve_item.book_id is not None
        results["c3_attacker_approve_guess_cleared"] = (
            approve_item.book_guess_id is None
        )
        results["c3_attacker_approve_fail_cleared"] = approve_item.fail_reason is None

        # attacker delete victim item (clears book_guess)
        results["c3_attacker_delete_other_exception"] = False
        results["c3_attacker_delete_status"] = 0
        results["c3_attacker_delete_guess_cleared"] = False
        results["c3_attacker_delete_book_none"] = False
        results["c3_attacker_delete_fail_unchanged"] = False
        results["c3_attacker_delete_item_exists"] = False
        try:
            req = self.factory.post("")
            req.user = self.attacker
            resp = views.delete_import_item(req, victim_job.id, delete_item.id)
            results["c3_attacker_delete_status"] = resp.status_code
        except Exception:
            results["c3_attacker_delete_other_exception"] = True
        delete_item.refresh_from_db()
        results["c3_attacker_delete_item_exists"] = models.ImportItem.objects.filter(
            id=delete_item.id
        ).exists()
        results["c3_attacker_delete_guess_cleared"] = (
            delete_item.book_guess_id is None
        )
        results["c3_attacker_delete_book_none"] = delete_item.book_id is None
        results["c3_attacker_delete_fail_unchanged"] = (
            delete_item.fail_reason == "no match"
        )

        # control: victim approves own separate item
        results["c3_owner_approve_other_exception"] = False
        results["c3_owner_approve_status"] = 0
        results["c3_owner_approve_book_set"] = False
        results["c3_owner_approve_guess_cleared"] = False
        try:
            req = self.factory.post("")
            req.user = self.victim
            with patch(
                "bookwyrm.models.import_job.import_item_task.delay"
            ) as mock:
                resp = views.approve_import_item(req, victim_job.id, owner_item.id)
                results["c3_owner_approve_task_called"] = mock.call_count == 1
            results["c3_owner_approve_status"] = resp.status_code
        except Exception:
            results["c3_owner_approve_other_exception"] = True
            results["c3_owner_approve_task_called"] = False
        owner_item.refresh_from_db()
        results["c3_owner_approve_book_set"] = owner_item.book_id is not None
        results["c3_owner_approve_guess_cleared"] = owner_item.book_guess_id is None
        _record(results)
