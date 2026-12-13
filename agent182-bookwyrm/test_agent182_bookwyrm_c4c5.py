"""Agent182 BookWyrm C4/C5 runtime verify (booleans/status only).

Adapted from bookwyrm/tests/views/lists/test_curate.py and
bookwyrm/tests/views/test_get_started.py @ 99ffe50: RequestFactory,
patch ActivitypubMixin.broadcast / broadcast_task.apply_async, create
users with stream-task patches.

C4: victim List with pending ListItems (approve-target edition title
contains marker ZZMARKER182, bool only printed); attacker non-editor
POSTs Curate (route /list/<list_id>/curate/, body item=&approved=)
approve then deny. Controls: attacker GET curate expects
raise_not_editable denial; victim approves own separate pending item.

C5: attacker POSTs GetStartedBooks (route /get-started/books/, body
<book_id>=<shelf_id>) with victim shelf id. Records ShelfBook row
shelf=victim/user=attacker via DB query. Control: attacker shelves a
different book to attacker's own shelf.
"""

import json
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.test.client import RequestFactory

from bookwyrm import models, views

MARKER = "ZZMARKER182"
BROADCAST = "bookwyrm.models.activitypub_mixin.ActivitypubMixin.broadcast"
APPLY_ASYNC = "bookwyrm.models.activitypub_mixin.broadcast_task.apply_async"


def _record(payload):
    line = "AGENT182_RESULTS " + json.dumps(payload, sort_keys=True)
    print(line, flush=True)
    try:
        with open("agent182_results.txt", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


class Agent182BookwyrmC4C5Tests(TestCase):
    """agent170 C4 (list curate POST) + C5 (get-started shelve)."""

    @classmethod
    def setUpTestData(cls):
        """basic users and books, mirrors upstream curate/get-started tests"""
        with (
            patch("bookwyrm.suggested_users.rerank_suggestions_task.delay"),
            patch("bookwyrm.activitystreams.populate_stream_task.delay"),
            patch("bookwyrm.lists_stream.populate_lists_task.delay"),
        ):
            cls.victim = models.User.objects.create_user(
                "victim182@local.com",
                "victim182@victim.mouse",
                "password",
                local=True,
                localname="victim182",
            )
            cls.attacker = models.User.objects.create_user(
                "attacker182@local.com",
                "attacker182@attacker.mouse",
                "password",
                local=True,
                localname="attacker182",
            )

        def _book(title, suffix):
            return models.Edition.objects.create(
                title=title,
                remote_id=f"https://example.com/book/agent182-{suffix}",
                parent_work=models.Work.objects.create(title=f"Work {suffix}"),
            )

        cls.book_marker = _book(f"{MARKER} Edition", "marker")
        cls.book_deny = _book("Agent182 Deny Edition", "deny")
        cls.book_owner = _book("Agent182 Owner Edition", "owner")
        cls.book_victim_shelf = _book("Agent182 VictimShelf Edition", "vshelf")
        cls.book_own_shelf = _book("Agent182 OwnShelf Edition", "oshelf")

    def setUp(self):
        self.factory = RequestFactory()

    def test_c4_curate_post_cross_user(self):
        """attacker approve/delete pending items on victim list via POST"""
        results = {
            "c4_victim_neq_attacker": self.victim.id != self.attacker.id,
            "c4_attacker_get_denied": False,
            "c4_attacker_get_other_exception": False,
            "c4_attacker_get_status": 0,
            "c4_attacker_approve_other_exception": False,
            "c4_attacker_approve_status": 0,
            "c4_attacker_approve_approved_flag": False,
            "c4_attacker_approve_item_exists": False,
            "c4_attacker_approve_in_victim_approved_list": False,
            "c4_marker_in_approved_edition_title": False,
            "c4_attacker_deny_other_exception": False,
            "c4_attacker_deny_status": 0,
            "c4_attacker_deny_item_removed": False,
            "c4_owner_approve_other_exception": False,
            "c4_owner_approve_status": 0,
            "c4_owner_approve_approved_flag": False,
        }
        with (
            patch(APPLY_ASYNC),
            patch("bookwyrm.lists_stream.remove_list_task.delay"),
        ):
            book_list = models.List.objects.create(
                name="Agent182 Victim List", user=self.victim
            )
            approve_item = models.ListItem.objects.create(
                book_list=book_list,
                user=self.attacker,
                edition=self.book_marker,
                approved=False,
                order=1,
            )
            deny_item = models.ListItem.objects.create(
                book_list=book_list,
                user=self.attacker,
                edition=self.book_deny,
                approved=False,
                order=2,
            )
            owner_item = models.ListItem.objects.create(
                book_list=book_list,
                user=self.victim,
                edition=self.book_owner,
                approved=False,
                order=3,
            )
        results["c4_initial_pending_count"] = models.ListItem.objects.filter(
            book_list=book_list, approved=False
        ).count()

        view = views.Curate.as_view()

        # control: GET curate page as attacker -> raise_not_editable denial
        try:
            req = self.factory.get("")
            req.user = self.attacker
            with patch(BROADCAST):
                resp = view(req, book_list.id)
            results["c4_attacker_get_status"] = resp.status_code
        except PermissionDenied:
            results["c4_attacker_get_denied"] = True
            results["c4_attacker_get_status"] = 403
        except Exception:
            results["c4_attacker_get_other_exception"] = True

        # attacker POST approve pending item on victim list
        try:
            req = self.factory.post(
                "", {"item": approve_item.id, "approved": "true"}
            )
            req.user = self.attacker
            with patch(BROADCAST):
                resp = view(req, book_list.id)
            results["c4_attacker_approve_status"] = resp.status_code
        except Exception:
            results["c4_attacker_approve_other_exception"] = True
        results["c4_attacker_approve_item_exists"] = models.ListItem.objects.filter(
            id=approve_item.id
        ).exists()
        if results["c4_attacker_approve_item_exists"]:
            approve_item.refresh_from_db()
            results["c4_attacker_approve_approved_flag"] = bool(approve_item.approved)
            results["c4_marker_in_approved_edition_title"] = (
                MARKER in (approve_item.edition.title or "")
            )
        results["c4_attacker_approve_in_victim_approved_list"] = (
            book_list.collection_queryset.filter(id=self.book_marker.id).exists()
        )

        # attacker POST deny/delete second pending item on victim list
        try:
            req = self.factory.post(
                "", {"item": deny_item.id, "approved": "false"}
            )
            req.user = self.attacker
            with patch(BROADCAST):
                resp = view(req, book_list.id)
            results["c4_attacker_deny_status"] = resp.status_code
        except Exception:
            results["c4_attacker_deny_other_exception"] = True
        results["c4_attacker_deny_item_removed"] = not models.ListItem.objects.filter(
            id=deny_item.id
        ).exists()

        # control: victim (list owner) approves own separate pending item
        try:
            req = self.factory.post(
                "", {"item": owner_item.id, "approved": "true"}
            )
            req.user = self.victim
            with patch(BROADCAST):
                resp = view(req, book_list.id)
            results["c4_owner_approve_status"] = resp.status_code
        except Exception:
            results["c4_owner_approve_other_exception"] = True
        if models.ListItem.objects.filter(id=owner_item.id).exists():
            owner_item.refresh_from_db()
            results["c4_owner_approve_approved_flag"] = bool(owner_item.approved)

        _record(results)
        self.assertEqual(results["c4_initial_pending_count"], 3)
        self.assertTrue(results["c4_attacker_get_denied"])
        self.assertFalse(results["c4_attacker_get_other_exception"])
        self.assertEqual(results["c4_attacker_get_status"], 403)
        self.assertFalse(results["c4_attacker_approve_other_exception"])
        self.assertEqual(results["c4_attacker_approve_status"], 302)
        self.assertTrue(results["c4_attacker_approve_approved_flag"])
        self.assertTrue(results["c4_attacker_approve_in_victim_approved_list"])
        self.assertTrue(results["c4_marker_in_approved_edition_title"])
        self.assertFalse(results["c4_attacker_deny_other_exception"])
        self.assertEqual(results["c4_attacker_deny_status"], 302)
        self.assertTrue(results["c4_attacker_deny_item_removed"])
        self.assertFalse(results["c4_owner_approve_other_exception"])
        self.assertEqual(results["c4_owner_approve_status"], 302)
        self.assertTrue(results["c4_owner_approve_approved_flag"])

    def test_c5_get_started_shelve_cross_user(self):
        """attacker shelves book onto victim shelf via get-started POST"""
        results = {
            "c5_victim_neq_attacker": self.victim.id != self.attacker.id,
            "c5_victim_shelf_found": False,
            "c5_attacker_shelf_found": False,
            "c5_before_no_victim_shelfbook": False,
            "c5_attacker_post_other_exception": False,
            "c5_attacker_post_status": 0,
            "c5_shelfbook_exists_db": False,
            "c5_shelfbook_shelf_is_victim": False,
            "c5_shelfbook_user_is_attacker": False,
            "c5_shelfbook_book_is_target": False,
            "c5_book_in_victim_shelf_books": False,
            "c5_control_other_exception": False,
            "c5_control_status": 0,
            "c5_control_shelfbook_exists_db": False,
            "c5_control_shelf_is_attacker": False,
            "c5_control_user_is_attacker": False,
        }
        victim_shelf = self.victim.shelf_set.first()
        attacker_shelf = self.attacker.shelf_set.first()
        results["c5_victim_shelf_found"] = victim_shelf is not None
        results["c5_attacker_shelf_found"] = attacker_shelf is not None
        self.assertIsNotNone(victim_shelf)
        self.assertIsNotNone(attacker_shelf)
        results["c5_before_no_victim_shelfbook"] = not models.ShelfBook.objects.filter(
            book=self.book_victim_shelf, shelf=victim_shelf
        ).exists()

        view = views.GetStartedBooks.as_view()

        # attacker POST <book_id>=<victim_shelf_id>
        try:
            req = self.factory.post(
                "",
                {str(self.book_victim_shelf.id): str(victim_shelf.id)},
            )
            req.user = self.attacker
            with patch(BROADCAST):
                resp = view(req)
            results["c5_attacker_post_status"] = resp.status_code
        except Exception:
            results["c5_attacker_post_other_exception"] = True
        row = models.ShelfBook.objects.filter(
            book=self.book_victim_shelf, shelf=victim_shelf
        ).first()
        results["c5_shelfbook_exists_db"] = row is not None
        if row is not None:
            results["c5_shelfbook_shelf_is_victim"] = row.shelf_id == victim_shelf.id
            results["c5_shelfbook_user_is_attacker"] = (
                row.user_id == self.attacker.id
            )
            results["c5_shelfbook_book_is_target"] = (
                row.book_id == self.book_victim_shelf.id
            )
        results["c5_book_in_victim_shelf_books"] = victim_shelf.books.filter(
            id=self.book_victim_shelf.id
        ).exists()

        # control: attacker shelves different book to own shelf
        try:
            req = self.factory.post(
                "",
                {str(self.book_own_shelf.id): str(attacker_shelf.id)},
            )
            req.user = self.attacker
            with patch(BROADCAST):
                resp = view(req)
            results["c5_control_status"] = resp.status_code
        except Exception:
            results["c5_control_other_exception"] = True
        crow = models.ShelfBook.objects.filter(
            book=self.book_own_shelf, shelf=attacker_shelf
        ).first()
        results["c5_control_shelfbook_exists_db"] = crow is not None
        if crow is not None:
            results["c5_control_shelf_is_attacker"] = (
                crow.shelf_id == attacker_shelf.id
            )
            results["c5_control_user_is_attacker"] = (
                crow.user_id == self.attacker.id
            )

        _record(results)
        self.assertTrue(results["c5_victim_shelf_found"])
        self.assertTrue(results["c5_before_no_victim_shelfbook"])
        self.assertFalse(results["c5_attacker_post_other_exception"])
        self.assertEqual(results["c5_attacker_post_status"], 302)
        self.assertTrue(results["c5_shelfbook_exists_db"])
        self.assertTrue(results["c5_shelfbook_shelf_is_victim"])
        self.assertTrue(results["c5_shelfbook_user_is_attacker"])
        self.assertTrue(results["c5_shelfbook_book_is_target"])
        self.assertTrue(results["c5_book_in_victim_shelf_books"])
        self.assertFalse(results["c5_control_other_exception"])
        self.assertEqual(results["c5_control_status"], 302)
        self.assertTrue(results["c5_control_shelfbook_exists_db"])
        self.assertTrue(results["c5_control_shelf_is_attacker"])
        self.assertTrue(results["c5_control_user_is_attacker"])
