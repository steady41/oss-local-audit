# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
"""Agent160 verification: foreign cycle dates via project advance-analytics chart.

Attacker is a workspace MEMBER + project-A MEMBER, not a member of secret
project B in the same workspace. GET on A's advance-analytics-charts with
cycle_id=<B cycle> should (secure) leak nothing; vulnerable code fetches the
Cycle by workspace slug only, so the daily series keys are B's exact dates
while counts (membership-filtered) stay zero.
Prints booleans only (fixture dates are computed in-test, never printed).
"""

import json
from datetime import datetime, timezone as dt_timezone
from uuid import uuid4

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import (
    Cycle,
    CycleIssue,
    Issue,
    Project,
    ProjectMember,
    State,
    User,
    WorkspaceMember,
)


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def _mk_user(tag):
    uid = uuid4().hex[:8]
    return User.objects.create(email=f"{tag}-{uid}@plane.so", username=f"{tag}_{uid}")


def _mk_project(workspace, owner, name, network):
    p = Project.objects.create(
        name=name,
        identifier=uuid4().hex[:5].upper(),
        workspace=workspace,
        created_by=owner,
        network=network,
    )
    return p


def _issue_with_cycle(workspace, project, cycle, owner, name):
    state = State.objects.create(name=f"{name} State", group="unstarted", project=project, workspace=workspace)
    issue = Issue.objects.create(name=f"{name} Issue", project=project, workspace=workspace, state=state)
    if cycle is not None:
        CycleIssue.objects.create(issue=issue, cycle=cycle, project=project, workspace=workspace)
    return issue


@pytest.mark.contract
class TestAgent160PlaneTop:
    @pytest.mark.django_db
    def test_foreign_cycle_dates_via_own_project_chart(self, workspace, create_user):
        # Attacker: workspace MEMBER, member of A only
        attacker = _mk_user("attacker160")
        WorkspaceMember.objects.create(workspace=workspace, member=attacker, role=15)

        # Non-member control user: no workspace membership at all
        outsider = _mk_user("outsider160")

        proj_a = _mk_project(workspace, create_user, "Agent160 A", network=2)
        ProjectMember.objects.create(project=proj_a, member=attacker, workspace=workspace, role=15)
        ProjectMember.objects.create(project=proj_a, member=create_user, workspace=workspace, role=20)

        proj_b = _mk_project(workspace, create_user, "Agent160 B Secret", network=0)
        ProjectMember.objects.create(project=proj_b, member=create_user, workspace=workspace, role=20)
        # attacker deliberately NOT a member of B

        b_start = datetime(2032, 3, 4, 10, 0, tzinfo=dt_timezone.utc)
        b_end = datetime(2032, 3, 11, 10, 0, tzinfo=dt_timezone.utc)
        a_start = datetime(2031, 1, 5, 10, 0, tzinfo=dt_timezone.utc)
        a_end = datetime(2031, 1, 9, 10, 0, tzinfo=dt_timezone.utc)

        cycle_b = Cycle.objects.create(
            name="B Cycle", project=proj_b, workspace=workspace, owned_by=create_user,
            start_date=b_start, end_date=b_end,
        )
        cycle_a = Cycle.objects.create(
            name="A Cycle", project=proj_a, workspace=workspace, owned_by=create_user,
            start_date=a_start, end_date=a_end,
        )
        _issue_with_cycle(workspace, proj_b, cycle_b, create_user, "B160")
        _issue_with_cycle(workspace, proj_a, cycle_a, create_user, "A160")

        b_start_str = cycle_b.start_date.date().strftime("%Y-%m-%d")
        b_end_str = cycle_b.end_date.date().strftime("%Y-%m-%d")
        a_start_str = cycle_a.start_date.date().strftime("%Y-%m-%d")
        a_end_str = cycle_a.end_date.date().strftime("%Y-%m-%d")

        url_b = (
            f"/api/workspaces/{workspace.slug}/projects/{proj_a.id}/advance-analytics-charts/"
            f"?type=work-items&cycle_id={cycle_b.id}"
        )
        url_a = (
            f"/api/workspaces/{workspace.slug}/projects/{proj_a.id}/advance-analytics-charts/"
            f"?type=work-items&cycle_id={cycle_a.id}"
        )

        resp_b = _client(attacker).get(url_b)
        resp_a = _client(attacker).get(url_a)
        resp_out = _client(outsider).get(url_b)

        def _keys(resp):
            try:
                data = resp.data.get("data") or []
                return [str(d.get("key")) for d in data if isinstance(d, dict)]
            except Exception:
                return []

        def _total_count(resp):
            try:
                return sum(int(d.get("count") or 0) for d in (resp.data.get("data") or []))
            except Exception:
                return -1

        keys_b = _keys(resp_b)
        keys_a = _keys(resp_a)
        results = {
            "b_status": int(resp_b.status_code),
            "a_cycle_status": int(resp_a.status_code),
            "outsider_status": int(resp_out.status_code),
            "b_start_present": b_start_str in keys_b,
            "b_end_present": b_end_str in keys_b,
            "b_dates_present": (b_start_str in keys_b) and (b_end_str in keys_b),
            "b_row_count": len(keys_b),
            "a_start_present": a_start_str in keys_a,
            "a_end_present": a_end_str in keys_a,
            "a_dates_present": (a_start_str in keys_a) and (a_end_str in keys_a),
            "b_counts_sum": _total_count(resp_b),
            "b_counts_exclude_b_issue": _total_count(resp_b) == 0,
            "attacker_not_member_b": not ProjectMember.objects.filter(
                project=proj_b, member=attacker, is_active=True
            ).exists(),
        }
        print("AGENT160_RESULTS " + json.dumps(results, sort_keys=True))

        # Controls (sanity): own cycle works, workspace outsider is denied
        assert results["attacker_not_member_b"] is True
        assert resp_a.status_code == status.HTTP_200_OK
        assert resp_out.status_code in (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND)
        # Claim under test: B's exact dates leak through A's chart endpoint
        assert resp_b.status_code == status.HTTP_200_OK
        assert results["b_dates_present"] is True
