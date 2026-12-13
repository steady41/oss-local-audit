"""Agent92 Paperless C1 verification (CI only, ephemeral test DB).

Hypothesis (agent88 C1 row 1): user B with a view grant on A's document
plus global add_sharelink can mint a public share link; document owner A
cannot DELETE that grantee-minted link; after A revokes B's view grant
the public slug still resolves anonymously.

Prints one compact AGENT92_RESULTS line (status codes + booleans only,
no slug, no document content beyond a fixed marker check). Assertions
encode the hypothesis so a green run == hypothesis held; the printed
line is emitted before assertions so the matrix survives a failure.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase

from documents.models import Document
from documents.models import ShareLink
from paperless_testing.dirs import DirectoriesMixin
from paperless_testing.factories import UserFactory
from paperless_testing.permissions import grant_global
from paperless_testing.permissions import grant_object

MARKER = b"ZZMARKER-92"


class Agent92PaperlessC1Test(DirectoriesMixin, APITestCase):
    def test_grantee_minted_link_survives_revoke(self) -> None:
        owner_a = UserFactory(username="agent92_owner_a")
        grant_global(
            owner_a,
            "view_document",
            "change_document",
            "view_sharelink",
            "add_sharelink",
            "delete_sharelink",
        )

        grantee_b = UserFactory(username="agent92_grantee_b")
        grant_global(grantee_b, "view_document", "add_sharelink")

        _, filename = tempfile.mkstemp(dir=self.dirs.originals_dir)
        Path(filename).write_bytes(MARKER + b" paperless-c1\n")
        doc = Document.objects.create(
            title="ZZMARKER-92-C1",
            content="ZZMARKER-92",
            filename=Path(filename).name,
            mime_type="application/pdf",
            owner=owner_a,
        )
        grant_object(grantee_b, doc, "view_document")

        # 1) B (view-grantee, not owner) mints a public link.
        grantee_b = User.objects.get(pk=grantee_b.pk)
        self.client.force_authenticate(grantee_b)
        mint = self.client.post(
            "/api/share_links/",
            {"document": doc.pk, "file_version": "original"},
            format="json",
        )
        link_id = mint.data.get("id") if mint.status_code == status.HTTP_201_CREATED else None
        slug = mint.data.get("slug") if link_id else None
        link_owner_is_b = False
        if link_id:
            link_owner_is_b = ShareLink.objects.get(pk=link_id).owner_id == grantee_b.pk

        # 2) Document owner A tries to DELETE B's link.
        owner_a = User.objects.get(pk=owner_a.pk)
        self.client.force_authenticate(owner_a)
        delete_resp = (
            self.client.delete(f"/api/share_links/{link_id}/")
            if link_id
            else None
        )
        delete_status = delete_resp.status_code if delete_resp else None

        # 3) A revokes B's view grant via the document API.
        revoke = self.client.patch(
            f"/api/documents/{doc.pk}/",
            {
                "set_permissions": {
                    "view": {"users": [], "groups": []},
                    "change": {"users": [], "groups": []},
                },
            },
            format="json",
        )
        # Sanity: B can no longer fetch the document detail after revoke.
        self.client.force_authenticate(grantee_b)
        b_doc_after = self.client.get(f"/api/documents/{doc.pk}/", format="json")

        # 4) Anonymous public resolution of the same slug.
        self.client.logout()
        anon = self.client.get(f"/share/{slug}") if slug else None
        anon_status = anon.status_code if anon else None
        marker_present = False
        if anon is not None and anon_status == status.HTTP_200_OK:
            body = b"".join(anon.streaming_content)
            marker_present = MARKER in body

        print(
            "AGENT92_RESULTS "
            f"mint={mint.status_code} "
            f"link_owner_is_b={link_owner_is_b} "
            f"owner_delete={delete_status} "
            f"revoke_patch={revoke.status_code} "
            f"b_doc_after_revoke={b_doc_after.status_code} "
            f"anon_resolve={anon_status} "
            f"marker_present={marker_present}",
            flush=True,
        )

        self.assertEqual(mint.status_code, status.HTTP_201_CREATED)
        self.assertTrue(link_owner_is_b)
        self.assertIn(
            delete_status,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )
        self.assertEqual(revoke.status_code, status.HTTP_200_OK)
        self.assertIn(
            b_doc_after.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
        )
        self.assertEqual(anon_status, status.HTTP_200_OK)
        self.assertTrue(marker_present)
