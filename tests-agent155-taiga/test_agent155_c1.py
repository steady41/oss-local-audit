# -*- coding: utf-8 -*-
# Agent155 TAIGA-C1-VERIFY: cross-project generated_from_issue/task leak.
# Prints booleans only (AGENT155_RESULTS ...). No subjects/ids printed.
from django.urls import reverse

from taiga.base.utils import json
from taiga.projects.models import Membership

from .. import factories as f

import pytest
pytestmark = pytest.mark.django_db(transaction=True)

MARKER_ISSUE = "ZZMARKER155"
MARKER_TASK = "ZZMARKER155TASK"
MARKER_LEGIT = "ZZMARKER155LEGIT"


def _origin(data, key):
    if data is None:
        return None
    if isinstance(data, dict):
        return data.get(key)
    return getattr(data, key, None)


def _origin_field(data, key, field):
    origin = _origin(data, key)
    if origin is None:
        return None
    if isinstance(origin, dict):
        return origin.get(field)
    return getattr(origin, field, None)


def _get_us(client, us):
    us.refresh_from_db()
    url = reverse("userstories-detail", kwargs={"pk": us.pk})
    resp = client.get(url)
    return resp


def _patch_generated(client, us, field, target_id):
    us.refresh_from_db()
    url = reverse("userstories-detail", kwargs={"pk": us.pk})
    data = {"version": us.version, field: target_id}
    return client.json.patch(url, json.dumps(data))


def test_agent155_taiga_c1(client):
    attacker = f.UserFactory.create()
    victim = f.UserFactory.create()

    proj_a = f.ProjectFactory.create(owner=attacker, is_private=True,
                                     anon_permissions=[], public_permissions=[])
    proj_b = f.ProjectFactory.create(owner=victim, is_private=True,
                                     anon_permissions=[], public_permissions=[])

    role_a = f.RoleFactory.create(project=proj_a,
                                  permissions=["view_us", "modify_us", "add_us"])
    f.MembershipFactory.create(project=proj_a, user=attacker, role=role_a, is_admin=False)

    role_b = f.RoleFactory.create(project=proj_b,
                                  permissions=["view_issues", "view_tasks", "view_us"])
    f.MembershipFactory.create(project=proj_b, user=victim, role=role_b, is_admin=False)

    status_a = f.UserStoryStatusFactory.create(project=proj_a)
    proj_a.default_us_status = status_a
    # US.save() creates RolePoints(points=project.default_points) for computable
    # roles; a None points_id breaks attach_role_points JSON on GET/PATCH
    # (iter1 DataError {"5":}). Mirror factories.create_userstory helper.
    proj_a.default_points = f.PointsFactory.create(project=proj_a)
    proj_a.save()
    proj_b.default_points = f.PointsFactory.create(project=proj_b)
    proj_b.default_us_status = f.UserStoryStatusFactory.create(project=proj_b)
    proj_b.save()

    issue_b = f.IssueFactory.create(
        project=proj_b, owner=victim, subject=MARKER_ISSUE, milestone=None,
        status=f.IssueStatusFactory.create(project=proj_b),
        severity=f.SeverityFactory.create(project=proj_b),
        priority=f.PriorityFactory.create(project=proj_b),
        type=f.IssueTypeFactory.create(project=proj_b),
    )
    task_b = f.TaskFactory.create(
        project=proj_b, owner=victim, subject=MARKER_TASK, milestone=None,
        user_story=None,
        status=f.TaskStatusFactory.create(project=proj_b),
    )
    issue_a = f.IssueFactory.create(
        project=proj_a, owner=attacker, subject=MARKER_LEGIT, milestone=None,
        status=f.IssueStatusFactory.create(project=proj_a),
        severity=f.SeverityFactory.create(project=proj_a),
        priority=f.PriorityFactory.create(project=proj_a),
        type=f.IssueTypeFactory.create(project=proj_a),
    )

    def make_us(subject):
        return f.UserStoryFactory.create(
            project=proj_a, owner=attacker, subject=subject,
            status=status_a, milestone=None, assigned_to=None)

    us_issue = make_us("A story issue-case")
    us_task = make_us("A story task-case")
    us_legit = make_us("A story legit-case")

    setup_attacker_member_a = Membership.objects.filter(project=proj_a, user=attacker).exists()
    setup_attacker_not_member_b = not Membership.objects.filter(project=proj_b, user=attacker).exists()
    proj_b_refresh = proj_b
    proj_b_refresh.refresh_from_db()
    setup_b_private = bool(proj_b_refresh.is_private) and not proj_b_refresh.anon_permissions and not proj_b_refresh.public_permissions

    client.login(attacker)

    # Direct access to victim B issue should be denied (contrast control).
    direct_resp = client.get(reverse("issues-detail", kwargs={"pk": issue_b.pk}))
    direct_b_issue_denied = direct_resp.status_code in (403, 404)

    # Main case: PATCH A story with generated_from_issue = private B issue.
    patch_issue_resp = _patch_generated(client, us_issue, "generated_from_issue", issue_b.id)
    issue_patch_200 = patch_issue_resp.status_code == 200
    issue_patch_400_or_403 = patch_issue_resp.status_code in (400, 403)
    get_issue_resp = _get_us(client, us_issue)
    issue_get_200 = get_issue_resp.status_code == 200
    issue_leak_subject = _origin_field(get_issue_resp.data, "origin_issue", "subject") == MARKER_ISSUE
    issue_origin_id_match = _origin_field(get_issue_resp.data, "origin_issue", "id") == issue_b.id
    issue_patch_subject_leak = _origin_field(patch_issue_resp.data, "origin_issue", "subject") == MARKER_ISSUE if patch_issue_resp.status_code == 200 else False

    # Control: same pattern via generated_from_task -> private B task.
    patch_task_resp = _patch_generated(client, us_task, "generated_from_task", task_b.id)
    task_patch_200 = patch_task_resp.status_code == 200
    task_patch_400_or_403 = patch_task_resp.status_code in (400, 403)
    get_task_resp = _get_us(client, us_task)
    task_get_200 = get_task_resp.status_code == 200
    task_leak_subject = _origin_field(get_task_resp.data, "origin_task", "subject") == MARKER_TASK
    task_origin_id_match = _origin_field(get_task_resp.data, "origin_task", "id") == task_b.id

    # Legit control: same-project (A) generated_from_issue should work.
    patch_legit_resp = _patch_generated(client, us_legit, "generated_from_issue", issue_a.id)
    legit_patch_200 = patch_legit_resp.status_code == 200
    get_legit_resp = _get_us(client, us_legit)
    legit_get_200 = get_legit_resp.status_code == 200
    legit_leak_subject = _origin_field(get_legit_resp.data, "origin_issue", "subject") == MARKER_LEGIT

    confirmed_issue = bool(issue_patch_200 and issue_get_200 and issue_leak_subject)
    confirmed_task = bool(task_patch_200 and task_get_200 and task_leak_subject)

    print(
        "AGENT155_RESULTS "
        "setup_attacker_member_A={} "
        "setup_attacker_not_member_B={} "
        "setup_B_private={} "
        "direct_B_issue_denied={} "
        "issue_patch_200={} issue_patch_400_or_403={} issue_get_200={} "
        "issue_leak_subject={} issue_origin_id_match={} issue_patch_subject_leak={} "
        "task_patch_200={} task_patch_400_or_403={} task_get_200={} "
        "task_leak_subject={} task_origin_id_match={} "
        "legit_patch_200={} legit_get_200={} legit_leak_subject={} "
        "confirmed_issue={} confirmed_task={}".format(
            setup_attacker_member_a,
            setup_attacker_not_member_b,
            setup_b_private,
            direct_b_issue_denied,
            issue_patch_200, issue_patch_400_or_403, issue_get_200,
            issue_leak_subject, issue_origin_id_match, issue_patch_subject_leak,
            task_patch_200, task_patch_400_or_403, task_get_200,
            task_leak_subject, task_origin_id_match,
            legit_patch_200, legit_get_200, legit_leak_subject,
            confirmed_issue, confirmed_task,
        ), flush=True)

    # Harness sanity only: legit same-project PATCH must work, else booleans
    # above cannot distinguish refuted from broken harness. Cross-project
    # outcomes are reported via booleans, not asserted.
    assert setup_attacker_member_a and setup_attacker_not_member_b and setup_b_private
    assert legit_patch_200 and legit_get_200 and legit_leak_subject
