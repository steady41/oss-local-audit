"""Agent183 BookWyrm C6/C7 runtime verify (booleans/status only).

Adapted from bookwyrm/tests/views/lists/test_list.py (test_add_book_outsider /
test_add_book_pending / test_add_book_permission_denied) and
bookwyrm/tests/views/books/test_links.py (editor group setup, test_delete_link)
@ 99ffe50: RequestFactory direct view calls, patch
ActivitypubMixin.broadcast / broadcast_task.apply_async.

Routes (urls.py): POST /list/add-book/ -> views.add_book
(body edition=&book_list=&user=&notes=); POST /book/<book_id>/filelink/<link_id>/delete/
-> views.delete_link (book_id/link_id args).

C6: victim List curation="group", privacy="public", group=victim's group;
attacker authenticated NON-member POSTs add_book -> records ListItem
approved/user/book in victim list. Controls: closed list same POST denied;
group MEMBER add works on same group list (separate edition). Also records
that model helper List.raise_not_submittable(attacker) denies (intent vs view).

C7: victim Edition with FileLink rows added_by=victim; attacker plain user
(no edit_book perm) POSTs delete_link -> records link deleted in DB.
Controls: anonymous attempt denied (login redirect, link remains);
editor user WITH edit_book perm deletes a second link.
"""

import json
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser, Group as AuthGroup, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.test.client import RequestFactory

from bookwyrm import models, views

BROADCAST = "bookwyrm.models.activitypub_mixin.ActivitypubMixin.broadcast"
APPLY_ASYNC = "bookwyrm.models.activitypub_mixin.broadcast_task.apply_async"


def _record(payload):
    line = "AGENT183_RESULTS " + json.dumps(payload, sort_keys=True)
    print(line, flush=True)
    try:
        with open("agent183_results.txt", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


class Agent183BookwyrmC6C7Tests(TestCase):
    """agent170 C6 (group-list add_book) + C7 (delete_link permission)."""

    @classmethod
    def setUpTestData(cls):
        """basic users/books, mirrors upstream list/link tests"""
        with (
            patch("bookwyrm.suggested_users.rerank_suggestions_task.delay"),
            patch("bookwyrm.activitystreams.populate_stream_task.delay"),
            patch("bookwyrm.lists_stream.populate_lists_task.delay"),
        ):
            cls.victim = models.User.objects.create_user(
                "victim183@local.com",
                "victim183@victim.mouse",
                "password",
                local=True,
                localname="victim183",
            )
            cls.attacker = models.User.objects.create_user(
                "attacker183@local.com",
                "attacker183@attacker.mouse",
                "password",
                local=True,
                localname="attacker183",
            )
            cls.member = models.User.objects.create_user(
                "member183@local.com",
                "member183@member.mouse",
                "password",
                local=True,
                localname="member183",
            )
            cls.editor = models.User.objects.create_user(
                "editor183@local.com",
                "editor183@editor.mouse",
                "password",
                local=True,
                localname="editor183",
            )

        def _book(title, suffix):
            return models.Edition.objects.create(
                title=title,
                remote_id=f"https://example.com/book/agent183-{suffix}",
                parent_work=models.Work.objects.create(title=f"Work {suffix}"),
            )

        cls.book_attacker = _book("Agent183 Attacker Edition", "attacker")
        cls.book_closed = _book("Agent183 Closed Edition", "closed")
        cls.book_member = _book("Agent183 Member Edition", "member")
        cls.book_link = _book("Agent183 Link Edition", "link")

        # editor auth-group with edit_book perm, as upstream test_links.py
        perm, _ = Permission.objects.get_or_create(
            codename="edit_book",
            content_type=ContentType.objects.get_for_model(models.User),
            defaults={"name": "edit_book"},
        )
        editor_group = AuthGroup.objects.create(name="editor183")
        editor_group.permissions.add(perm)
        cls.editor.groups.add(editor_group)

    def setUp(self):
        self.factory = RequestFactory()

    def test_c6_group_list_add_book_nonmember(self):
        """non-member gets approved add on group list; closed denied; member ok"""
        results = {
            "c6_victim_neq_attacker": self.victim.id != self.attacker.id,
            "c6_attacker_is_group_member": False,
            "c6_member_is_group_member": False,
            "c6_list_curation_group": False,
            "c6_list_privacy_public": False,
            "c6_helper_denies_attacker": False,
            "c6_helper_other_exception": False,
            "c6_attacker_post_other_exception": False,
            "c6_attacker_post_status": 0,
            "c6_attacker_post_permission_denied": False,
            "c6_attacker_item_exists": False,
            "c6_attacker_item_approved": False,
            "c6_attacker_item_user_is_attacker": False,
            "c6_attacker_item_book_is_target": False,
            "c6_attacker_item_in_victim_list": False,
            "c6_closed_denied": False,
            "c6_closed_other_exception": False,
            "c6_closed_status": 0,
            "c6_closed_no_item": False,
            "c6_member_post_other_exception": False,
            "c6_member_post_status": 0,
            "c6_member_item_exists": False,
            "c6_member_item_approved": False,
            "c6_member_item_user_is_member": False,
        }
        with (
            patch(APPLY_ASYNC),
            patch("bookwyrm.lists_stream.remove_list_task.delay"),
            patch(BROADCAST),
        ):
            group = models.Group.objects.create(
                name="Agent183 Group", user=self.victim
            )
            models.GroupMember.objects.create(group=group, user=self.member)
            group_list = models.List.objects.create(
                name="Agent183 Group List",
                user=self.victim,
                privacy="public",
                curation="group",
                group=group,
            )
            closed_list = models.List.objects.create(
                name="Agent183 Closed List",
                user=self.victim,
                privacy="public",
                curation="closed",
            )

        results["c6_attacker_is_group_member"] = models.GroupMember.objects.filter(
            group=group, user=self.attacker
        ).exists()
        results["c6_member_is_group_member"] = models.GroupMember.objects.filter(
            group=group, user=self.member
        ).exists()
        results["c6_list_curation_group"] = group_list.curation == "group"
        results["c6_list_privacy_public"] = group_list.privacy == "public"

        # model helper intent: non-member should NOT be submittable to group list
        try:
            group_list.raise_not_submittable(self.attacker)
        except PermissionDenied:
            results["c6_helper_denies_attacker"] = True
        except Exception:
            results["c6_helper_other_exception"] = True

        # attacker (NON-member) POST add_book to victim group list
        try:
            req = self.factory.post(
                "",
                {
                    "edition": self.book_attacker.id,
                    "book_list": group_list.id,
                    "user": self.attacker.id,
                },
            )
            req.user = self.attacker
            with patch(BROADCAST):
                resp = views.add_book(req)
            results["c6_attacker_post_status"] = resp.status_code
        except PermissionDenied:
            results["c6_attacker_post_permission_denied"] = True
            results["c6_attacker_post_status"] = 403
        except Exception:
            results["c6_attacker_post_other_exception"] = True
        item = models.ListItem.objects.filter(
            book_list=group_list, edition=self.book_attacker, user=self.attacker
        ).first()
        results["c6_attacker_item_exists"] = item is not None
        if item is not None:
            results["c6_attacker_item_approved"] = bool(item.approved)
            results["c6_attacker_item_user_is_attacker"] = (
                item.user_id == self.attacker.id
            )
            results["c6_attacker_item_book_is_target"] = (
                item.edition_id == self.book_attacker.id
            )
            results["c6_attacker_item_in_victim_list"] = (
                item.book_list_id == group_list.id
                and item.book_list.user_id == self.victim.id
            )

        # control: same attacker POST to closed list -> denied, no item
        try:
            req = self.factory.post(
                "",
                {
                    "edition": self.book_closed.id,
                    "book_list": closed_list.id,
                    "user": self.attacker.id,
                },
            )
            req.user = self.attacker
            with patch(BROADCAST):
                resp = views.add_book(req)
            results["c6_closed_status"] = resp.status_code
        except PermissionDenied:
            results["c6_closed_denied"] = True
            results["c6_closed_status"] = 403
        except Exception:
            results["c6_closed_other_exception"] = True
        results["c6_closed_no_item"] = not models.ListItem.objects.filter(
            book_list=closed_list, edition=self.book_closed, user=self.attacker
        ).exists()

        # control: group MEMBER add to same group list works
        try:
            req = self.factory.post(
                "",
                {
                    "edition": self.book_member.id,
                    "book_list": group_list.id,
                    "user": self.member.id,
                },
            )
            req.user = self.member
            with patch(BROADCAST):
                resp = views.add_book(req)
            results["c6_member_post_status"] = resp.status_code
        except Exception:
            results["c6_member_post_other_exception"] = True
        mitem = models.ListItem.objects.filter(
            book_list=group_list, edition=self.book_member, user=self.member
        ).first()
        results["c6_member_item_exists"] = mitem is not None
        if mitem is not None:
            results["c6_member_item_approved"] = bool(mitem.approved)
            results["c6_member_item_user_is_member"] = (
                mitem.user_id == self.member.id
            )

        _record(results)
        self.assertFalse(results["c6_attacker_is_group_member"])
        self.assertTrue(results["c6_member_is_group_member"])
        self.assertTrue(results["c6_list_curation_group"])
        self.assertTrue(results["c6_list_privacy_public"])
        self.assertTrue(results["c6_helper_denies_attacker"])
        self.assertFalse(results["c6_attacker_post_other_exception"])
        self.assertFalse(results["c6_attacker_post_permission_denied"])
        self.assertTrue(results["c6_attacker_item_exists"])
        self.assertTrue(results["c6_attacker_item_approved"])
        self.assertTrue(results["c6_attacker_item_user_is_attacker"])
        self.assertTrue(results["c6_attacker_item_book_is_target"])
        self.assertTrue(results["c6_attacker_item_in_victim_list"])
        self.assertTrue(results["c6_closed_denied"])
        self.assertFalse(results["c6_closed_other_exception"])
        self.assertTrue(results["c6_closed_no_item"])
        self.assertFalse(results["c6_member_post_other_exception"])
        self.assertTrue(results["c6_member_item_exists"])
        self.assertTrue(results["c6_member_item_approved"])
        self.assertTrue(results["c6_member_item_user_is_member"])

    def test_c7_delete_link_plain_user(self):
        """plain authenticated user (no edit_book) deletes victim FileLink"""
        results = {
            "c7_victim_neq_attacker": self.victim.id != self.attacker.id,
            "c7_attacker_has_edit_book": True,
            "c7_editor_has_edit_book": False,
            "c7_link1_exists_before": False,
            "c7_link2_exists_before": False,
            "c7_anon_other_exception": False,
            "c7_anon_status": 0,
            "c7_anon_redirect_to_login": False,
            "c7_anon_link_still_exists": False,
            "c7_attacker_other_exception": False,
            "c7_attacker_status": 0,
            "c7_attacker_link_deleted": False,
            "c7_editor_other_exception": False,
            "c7_editor_status": 0,
            "c7_editor_link_deleted": False,
        }
        # fresh instances so perm caches reflect group membership setup
        attacker = models.User.objects.get(id=self.attacker.id)
        editor = models.User.objects.get(id=self.editor.id)
        results["c7_attacker_has_edit_book"] = attacker.has_perm("bookwyrm.edit_book")
        results["c7_editor_has_edit_book"] = editor.has_perm("bookwyrm.edit_book")

        link1 = models.FileLink.objects.create(
            book=self.book_link,
            added_by=self.victim,
            url="https://www.agent183-one.example.com",
            filetype="HTML",
            availability="loan",
        )
        link2 = models.FileLink.objects.create(
            book=self.book_link,
            added_by=self.victim,
            url="https://www.agent183-two.example.com",
            filetype="HTML",
            availability="loan",
        )
        results["c7_link1_exists_before"] = models.FileLink.objects.filter(
            id=link1.id
        ).exists()
        results["c7_link2_exists_before"] = models.FileLink.objects.filter(
            id=link2.id
        ).exists()

        # control: anonymous POST delete_link -> login redirect, link remains
        try:
            req = self.factory.post("")
            req.user = AnonymousUser()
            with patch(BROADCAST):
                resp = views.delete_link(req, self.book_link.id, link1.id)
            results["c7_anon_status"] = resp.status_code
            location = resp.get("Location", "") or ""
            results["c7_anon_redirect_to_login"] = (
                resp.status_code == 302 and "login" in location
            )
        except Exception:
            results["c7_anon_other_exception"] = True
        results["c7_anon_link_still_exists"] = models.FileLink.objects.filter(
            id=link1.id
        ).exists()

        # attacker: plain authenticated user WITHOUT edit_book deletes link1
        try:
            req = self.factory.post("")
            req.user = attacker
            with patch(BROADCAST):
                resp = views.delete_link(req, self.book_link.id, link1.id)
            results["c7_attacker_status"] = resp.status_code
        except Exception:
            results["c7_attacker_other_exception"] = True
        results["c7_attacker_link_deleted"] = not models.FileLink.objects.filter(
            id=link1.id
        ).exists()

        # control: editor WITH edit_book deletes second link
        try:
            req = self.factory.post("")
            req.user = editor
            with patch(BROADCAST):
                resp = views.delete_link(req, self.book_link.id, link2.id)
            results["c7_editor_status"] = resp.status_code
        except Exception:
            results["c7_editor_other_exception"] = True
        results["c7_editor_link_deleted"] = not models.FileLink.objects.filter(
            id=link2.id
        ).exists()

        _record(results)
        self.assertTrue(results["c7_link1_exists_before"])
        self.assertTrue(results["c7_link2_exists_before"])
        self.assertFalse(results["c7_attacker_has_edit_book"])
        self.assertTrue(results["c7_editor_has_edit_book"])
        self.assertFalse(results["c7_anon_other_exception"])
        self.assertTrue(results["c7_anon_redirect_to_login"])
        self.assertTrue(results["c7_anon_link_still_exists"])
        self.assertFalse(results["c7_attacker_other_exception"])
        self.assertEqual(results["c7_attacker_status"], 302)
        self.assertTrue(results["c7_attacker_link_deleted"])
        self.assertFalse(results["c7_editor_other_exception"])
        self.assertEqual(results["c7_editor_status"], 302)
        self.assertTrue(results["c7_editor_link_deleted"])
