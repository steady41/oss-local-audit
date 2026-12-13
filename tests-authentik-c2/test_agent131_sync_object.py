"""Agent131: outgoing-sync POST sync/object permission check (Agent105 C2).

Endpoint: OutgoingSyncProviderStatusMixin.sync_object
(authentik/lib/sync/outgoing/api.py:57), mixed into SCIMProviderViewSet.
The dramatiq actor is mocked at send_with_options (task-dispatch boundary:
asserts dispatch + captured kwargs, not full sync completion).
Prints booleans/integers only (no ids, usernames, emails, or tokens).
Hypothesis itself is NOT asserted (verdict read from printed booleans);
unauthenticated-denied and superuser-allowed controls are asserted
(failure = setup breakage).
"""

from unittest.mock import MagicMock, patch

from django_dramatiq_postgres.models import TaskState
from rest_framework.test import APIClient, APITestCase

from authentik.core.models import User
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.lib.generators import generate_id
from authentik.lib.utils.reflection import class_to_path
from authentik.providers.scim.api.providers import SCIMProviderViewSet
from authentik.providers.scim.models import SCIMProvider
from authentik.tasks.models import Task


class TestAgent131SyncObject(APITestCase):
    """Perm-less authenticated user vs unauthenticated vs superuser on sync/object."""

    def setUp(self) -> None:
        self.provider = SCIMProvider.objects.create(
            name=generate_id(),
            url="https://localhost",
            token=generate_id(),
            exclude_users_service_account=True,
            dry_run=True,
        )
        self.victim = create_test_user()
        self.permless = create_test_user()
        # authentik User.is_superuser is a cached_property derived from superuser-group
        # membership (is_staff likewise a read-only property); use the stock helper.
        self.superuser = create_test_admin_user()
        self.fake_task = Task.objects.create(actor_name="agent131.fake", state=TaskState.DONE)
        self.url = f"/api/v3/providers/scim/{self.provider.pk}/sync/object/"

    def _post(self, user, override_dry_run):
        """POST sync/object with the sync actor mocked; return (status, called, captured_override)."""
        mock_actor = MagicMock()
        fake_msg = MagicMock()
        fake_msg.get_result.return_value = None
        fake_msg.options = {"task": self.fake_task}
        mock_actor.send_with_options.return_value = fake_msg
        client = APIClient()
        if user is None:
            client.force_authenticate(user=None)
        else:
            client.force_authenticate(user=user)
        with patch.object(SCIMProviderViewSet, "sync_objects_task", mock_actor):
            response = client.post(
                self.url,
                data={
                    "sync_object_model": class_to_path(User),
                    "sync_object_id": str(self.victim.pk),
                    "override_dry_run": override_dry_run,
                },
                format="json",
            )
        called = mock_actor.send_with_options.called
        captured = None
        if called:
            captured = mock_actor.send_with_options.call_args.kwargs["kwargs"][
                "override_dry_run"
            ]
        return response.status_code, called, captured

    def test_c2_sync_object_permissions(self):
        """Unauthenticated, perm-less (dry_run true+false), and superuser controls."""
        pre_view = self.permless.has_perm("authentik_providers_scim.view_scimprovider")
        pre_add = self.permless.has_perm("authentik_providers_scim.add_scimprovider")
        pre_change = self.permless.has_perm("authentik_providers_scim.change_scimprovider")

        unauth_status, unauth_called, _ = self._post(None, True)
        print(
            f"AGENT131-UNAUTH status={unauth_status} sync_called={unauth_called} "
            f"is_superuser={bool(self.permless.is_superuser)}"
        )

        pl_status, pl_called, pl_override = self._post(self.permless, True)
        print(
            f"AGENT131-PERMLESS status={pl_status} sync_called={pl_called} "
            f"override_captured={pl_override} is_superuser={bool(self.permless.is_superuser)} "
            f"has_view_scimprovider={pre_view} has_add_scimprovider={pre_add} "
            f"has_change_scimprovider={pre_change} in_any_group={self.permless.groups.exists()}"
        )

        plf_status, plf_called, plf_override = self._post(self.permless, False)
        print(
            f"AGENT131-PERMLESS-FALSE status={plf_status} sync_called={plf_called} "
            f"override_captured={plf_override}"
        )

        su_status, su_called, su_override = self._post(self.superuser, True)
        print(
            f"AGENT131-SUPERUSER status={su_status} sync_called={su_called} "
            f"override_captured={su_override} is_superuser={bool(self.superuser.is_superuser)}"
        )

        # Controls (setup sanity): unauthenticated denied without dispatch,
        # superuser allowed with dispatch. Hypothesis outcome not asserted.
        self.assertIn(unauth_status, (401, 403))
        self.assertFalse(unauth_called)
        self.assertEqual(su_status, 200)
        self.assertTrue(su_called)
        self.assertEqual(su_override, True)
