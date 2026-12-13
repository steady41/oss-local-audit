# -*- coding: utf-8 -*-
# Agent163 TAIGA-C2-VERIFY: EpicRelatedUserStory single create cross-project.
# Adapted from tests/integration/resources_permissions/
# test_epics_related_userstories_resources.py (create ~231-302,
# bulk_create both-sides ~463-497) in taigaio/taiga-back @ agent137 ref.
# epics/api.py (taiga/projects/epics/api.py): single create 263-268 checks
# "create" (modify_epic) on URL epic only; pre_save 232-239 checks
# epic==URL only; bulk_create 278-282 checks epic AND body project.
# Prints booleans/status only (AGENT163_RESULTS ...). No subjects/ids printed.
from django.urls import reverse

from taiga.base.utils import json
from taiga.projects.epics.models import RelatedUserStory
from taiga.projects.models import Membership

from .. import factories as f

import pytest
pytestmark = pytest.mark.django_db

MARKER_B = "ZZMARKER163B"
MARKER_A = "ZZMARKER163A"
MARKER_BULK = "ZZMARKER163BULK"


def _data(resp):
    data = getattr(resp, "data", None)
    if data is not None:
        return data
    try:
        return json.loads(resp.content.decode("utf-8"))
    except Exception:
        return None


def _counts_total(data):
    if not isinstance(data, dict):
        return None
    counts = data.get("user_stories_counts")
    if isinstance(counts, dict):
        return counts.get("total")
    if isinstance(counts, str):
        try:
            parsed = json.loads(counts)
        except Exception:
            return None
        if isinstance(parsed, dict):
            return parsed.get("total")
        return parsed
    if isinstance(counts, int):
        return counts
    return None


def test_agent163_taiga_c2(client):
    attacker = f.UserFactory.create()
    victim = f.UserFactory.create()

    proj_a = f.ProjectFactory.create(owner=attacker, is_private=True,
                                     anon_permissions=[], public_permissions=[])
    proj_b = f.ProjectFactory.create(owner=victim, is_private=True,
                                     anon_permissions=[], public_permissions=[])

    # Attacker: member of A only, with modify_epic (not admin/superuser).
    role_a = f.RoleFactory.create(project=proj_a,
                                  permissions=["view_epics", "modify_epic", "view_us", "add_epic"])
    f.MembershipFactory.create(project=proj_a, user=attacker, role=role_a, is_admin=False)

    role_b = f.RoleFactory.create(project=proj_b,
                                  permissions=["view_epics", "modify_epic", "view_us"])
    f.MembershipFactory.create(project=proj_b, user=victim, role=role_b, is_admin=False)

    # Mirror agent155 iter2 lesson: default_points must be set before
    # UserStory creation, else RolePoints(points_id=NULL) breaks attach.
    status_a = f.UserStoryStatusFactory.create(project=proj_a)
    proj_a.default_us_status = status_a
    proj_a.default_points = f.PointsFactory.create(project=proj_a)
    proj_a.save()
    status_b = f.UserStoryStatusFactory.create(project=proj_b)
    proj_b.default_us_status = status_b
    proj_b.default_points = f.PointsFactory.create(project=proj_b)
    proj_b.save()

    epic_status_a = f.EpicStatusFactory.create(project=proj_a)
    epic_a = f.EpicFactory.create(project=proj_a, owner=attacker,
                                  status=epic_status_a, subject="A epic163")
    proj_a.default_epic_status = epic_status_a
    proj_a.save()

    story_b = f.UserStoryFactory.create(
        project=proj_b, owner=victim, subject=MARKER_B,
        status=status_b, milestone=None, assigned_to=None)
    story_a = f.UserStoryFactory.create(
        project=proj_a, owner=attacker, subject=MARKER_A,
        status=status_a, milestone=None, assigned_to=None)

    setup_attacker_member_a = Membership.objects.filter(project=proj_a, user=attacker).exists()
    setup_attacker_not_member_b = not Membership.objects.filter(project=proj_b, user=attacker).exists()
    proj_b.refresh_from_db()
    setup_b_private = bool(proj_b.is_private) and not proj_b.anon_permissions and not proj_b.public_permissions
    setup_epic_in_a = epic_a.project_id == proj_a.id
    setup_story_b_in_b = story_b.project_id == proj_b.id
    setup_cross_project = epic_a.project_id != story_b.project_id

    client.login(attacker)

    # Direct access to victim B story should be denied (contrast control).
    direct_resp = client.get(reverse("userstories-detail", kwargs={"pk": story_b.pk}))
    direct_b_story_denied = direct_resp.status_code in (403, 404)

    # Control FIRST: bulk_create same-direction link (epic in A, story
    # project B) should be denied: bulk_create checks both epic project
    # and body project_id (epics/api.py:278-282; existing test 463-497).
    bulk_url = reverse('epics-related-userstories-bulk-create', args=[epic_a.pk])
    bulk_body = json.dumps({"bulk_userstories": MARKER_BULK, "project_id": proj_b.id})
    bulk_resp = client.post(bulk_url, bulk_body, content_type='application/json')
    bulk_create_status = bulk_resp.status_code
    bulk_denied = bulk_create_status in (400, 403)
    bulk_no_b_story = not proj_b.user_stories.filter(subject=MARKER_BULK).exists()
    bulk_no_relation_yet = not RelatedUserStory.objects.filter(epic=epic_a).exists()

    # Main case: single POST create linking existing private-B story to A epic.
    single_url = reverse('epics-related-userstories-list', args=[epic_a.pk])
    single_body = json.dumps({"user_story": story_b.id, "epic": epic_a.id})
    single_resp = client.post(single_url, single_body, content_type='application/json')
    single_create_status = single_resp.status_code
    single_create_201 = single_create_status == 201
    single_denied = single_create_status in (400, 403, 404)

    # Readback 1: GET A epic related-userstories list contains B story id.
    list_resp = client.get(single_url)
    list_200 = list_resp.status_code == 200
    list_data = _data(list_resp)
    b_story_in_epic_list = bool(
        isinstance(list_data, list)
        and any(isinstance(x, dict) and x.get("user_story") == story_b.id for x in list_data))

    # Readback 2: DB relation (epic_a -> story_b) exists.
    b_story_in_epic_db = RelatedUserStory.objects.filter(
        epic=epic_a, user_story=story_b).exists()
    b_story_in_epic = bool(b_story_in_epic_list and b_story_in_epic_db)

    # Readback 3: GET A epic detail user_stories_counts total reflects link.
    epic_resp = client.get(reverse("epics-detail", kwargs={"pk": epic_a.pk}))
    epic_get_200 = epic_resp.status_code == 200
    counts_total_after_single = _counts_total(_data(epic_resp))
    counts_total_is_1 = counts_total_after_single == 1
    counts_total_ge_1 = bool(isinstance(counts_total_after_single, int)
                             and counts_total_after_single >= 1)

    # Legit control: single create same-project (A story -> A epic) works.
    legit_body = json.dumps({"user_story": story_a.id, "epic": epic_a.id})
    legit_resp = client.post(single_url, legit_body, content_type='application/json')
    legit_create_status = legit_resp.status_code
    legit_create_201 = legit_create_status == 201
    legit_list_resp = client.get(single_url)
    legit_list_data = _data(legit_list_resp)
    legit_in_epic = bool(
        isinstance(legit_list_data, list)
        and any(isinstance(x, dict) and x.get("user_story") == story_a.id
                for x in legit_list_data))

    confirmed_c2 = bool(single_create_201 and b_story_in_epic)

    print(
        "AGENT163_RESULTS "
        "setup_attacker_member_A={} setup_attacker_not_member_B={} "
        "setup_B_private={} setup_epic_in_A={} setup_story_B_in_B={} "
        "setup_cross_project={} direct_B_story_denied={} "
        "bulk_create_status={} bulk_denied={} bulk_no_B_story={} "
        "bulk_no_relation_yet={} "
        "single_create_status={} single_create_201={} single_denied={} "
        "list_200={} b_story_in_epic={} b_story_in_epic_list={} "
        "b_story_in_epic_db={} epic_get_200={} counts_total_is_1={} "
        "counts_total_ge_1={} "
        "legit_create_status={} legit_create_201={} legit_in_epic={} "
        "confirmed_C2={}".format(
            setup_attacker_member_a, setup_attacker_not_member_b,
            setup_b_private, setup_epic_in_a, setup_story_b_in_b,
            setup_cross_project, direct_b_story_denied,
            bulk_create_status, bulk_denied, bulk_no_b_story,
            bulk_no_relation_yet,
            single_create_status, single_create_201, single_denied,
            list_200, b_story_in_epic, b_story_in_epic_list,
            b_story_in_epic_db, epic_get_200, counts_total_is_1,
            counts_total_ge_1,
            legit_create_status, legit_create_201, legit_in_epic,
            confirmed_c2,
        ), flush=True)

    # Harness sanity only: setup + legit same-project single link must
    # work, else booleans above cannot distinguish refuted from broken
    # harness. Cross-project/bulk outcomes reported via booleans.
    assert setup_attacker_member_a and setup_attacker_not_member_b and setup_b_private
    assert setup_epic_in_a and setup_story_b_in_b and setup_cross_project
    assert legit_create_201 and legit_in_epic
