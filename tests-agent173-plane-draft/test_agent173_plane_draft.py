# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
"""Agent173 verification: workspace ADMIN non-creator deletes another's draft.

Agent154 section 4 (secondary, code-only): WorkspaceDraftIssueViewSet.destroy
(app/views/workspace/draft.py) uses DraftIssue.objects.get(workspace__slug=slug, pk=pk)
with no created_by filter, unlike retrieve/partial_update/create_draft_to_issue.
Decorator allows workspace ADMIN (role branch) or creator. Retrieve for admin
non-owner correctly 404s (handler filters created_by=request.user).

This is ONE test: A1 creator (workspace MEMBER) owns draft1+draft2;
A2 workspace ADMIN (20, non-creator); M plain MEMBER (15, non-creator).
Order: A2 GET draft1, M DELETE draft1, A2 DELETE draft1, A1 DELETE own draft2 (last).
Prints booleans/status only (no ids, slugs, names, or fixture data).
Runtime verdict is on mechanism only; admin-moderation by-design is disputed.
"""

import json
from unittest import mock
from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from plane.db.models import (
    DraftIssue,
    Project,
    User,
    WorkspaceMember,
)


@pytest.fixture(autouse=True)
def _no_activity(db):
    with (
        mock.patch("plane.app.views.workspace.draft.issue_activity"),
        mock.patch("plane.app.views.workspace.draft.base_host", return_value="http://testserver"),
        mock.patch("plane.db.mixins.soft_delete_related_objects"),
    ):
        yield


def _user(tag):
    uid = uuid4().hex[:8]
    return User.objects.create(email=f"{tag}-{uid}@plane.so", username=f"{tag}_{uid}")


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def _draft(workspace, project, author, name):
    draft = DraftIssue(name=name, workspace=workspace, project=project)
    draft.save(created_by_id=author.id)
    return draft


@pytest.mark.contract
class TestAgent173PlaneDraft:
    @pytest.mark.django_db
    def test_workspace_admin_noncreator_delete(self, workspace, create_user):
        # A1 creator: plain workspace MEMBER
        a1 = _user("a1creator173")
        WorkspaceMember.objects.create(workspace=workspace, member=a1, role=15)
        # A2 attacker: workspace ADMIN, not draft creator
        a2 = _user("a2admin173")
        WorkspaceMember.objects.create(workspace=workspace, member=a2, role=20)
        # M: plain MEMBER non-admin non-creator
        m = _user("member173")
        WorkspaceMember.objects.create(workspace=workspace, member=m, role=15)

        project = Project(name="Agent173 Project", identifier="A173P", workspace=workspace)
        project.save(created_by_id=create_user.id)

        draft1 = _draft(workspace, project, a1, "DraftOne173")
        draft2 = _draft(workspace, project, a1, "DraftTwo173")
        draft1.refresh_from_db()
        draft2.refresh_from_db()

        url1 = f"/api/workspaces/{workspace.slug}/draft-issues/{draft1.id}/"
        url2 = f"/api/workspaces/{workspace.slug}/draft-issues/{draft2.id}/"

        # Control 1: admin non-owner GET (expect 404 unreadable, per siblings)
        admin_get = _client(a2).get(url1)
        admin_get_status = int(admin_get.status_code)
        exists_after_admin_get = DraftIssue.objects.filter(pk=draft1.id).exists()

        # Control 2: plain MEMBER non-admin non-creator DELETE (expect denied 403)
        member_delete = _client(m).delete(url1)
        member_delete_status = int(member_delete.status_code)
        exists_after_member_delete = DraftIssue.objects.filter(pk=draft1.id).exists()

        # Claim: workspace ADMIN non-creator DELETE draft1
        admin_delete = _client(a2).delete(url1)
        admin_delete_status = int(admin_delete.status_code)
        draft_gone = not DraftIssue.objects.filter(pk=draft1.id).exists()

        # Control 3 (last, separate draft): creator A1 deletes own draft2
        creator_delete = _client(a1).delete(url2)
        creator_delete_status = int(creator_delete.status_code)
        creator_draft_gone = not DraftIssue.objects.filter(pk=draft2.id).exists()

        results = {
            "admin_delete_status": admin_delete_status,
            "draft_gone": bool(draft_gone),
            "admin_get_status": admin_get_status,
            "member_delete_status": member_delete_status,
            "creator_delete_status": creator_delete_status,
            "creator_draft_gone": bool(creator_draft_gone),
            "exists_after_admin_get": bool(exists_after_admin_get),
            "exists_after_member_delete": bool(exists_after_member_delete),
            "a2_not_creator": bool(draft1.created_by_id != a2.id),
            "a1_is_creator": bool(draft1.created_by_id == a1.id),
            "member_not_creator": bool(draft1.created_by_id != m.id),
        }
        print("AGENT173_RESULTS " + json.dumps(results, sort_keys=True))

        # Controls (sanity): admin cannot read, member denied, creator can delete own
        assert admin_get_status == 404
        assert exists_after_admin_get is True
        assert member_delete_status == 403
        assert exists_after_member_delete is True
        assert creator_delete_status == 204
        assert creator_draft_gone is True
        # Claim under test: admin non-creator DELETE succeeds and draft is gone
        assert admin_delete_status == 204
        assert draft_gone is True
