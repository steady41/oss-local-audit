"""Agent157 LINKDING-C1 verify.

Candidate (agent147 s7): views/access.py:19 bookmark_read public path
requires shared+enable_public_sharing only, while lists/feeds/API require
enable_sharing too (queries.py:53-55).

Combo reproduced by DIRECT profile save (setup_user in helpers.py saves
UserProfile fields directly; this is NOT the settings UI, whose JS in
templates/settings/general.html:366-377 unchecks public sharing when
sharing is off). A separate crafted-POST probe records whether the
server-side UserProfileForm (no clean() coupling) also accepts the combo.
"""

import json
import os

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from bookmarks.models import Bookmark, UserProfile
from bookmarks.tests.helpers import BookmarkFactoryMixin, HtmlTestMixin

MARKER = "ZZMARKER157"


class Agent157LinkdingC1TestCase(TestCase, BookmarkFactoryMixin, HtmlTestMixin):
    def setUp(self):
        self.setup_temp_assets_dir()

    def _content(self, response):
        if getattr(response, "streaming", False):
            return b"".join(response.streaming_content).decode("utf-8", "ignore")
        return response.content.decode("utf-8", "ignore")

    def _has_details_modal(self, response):
        soup = self.make_soup(self._content(response))
        return soup.select_one("ld-details-modal") is not None

    def _setup_asset_with_marker(self, bookmark):
        filename = f"temp_{bookmark.id}.html"
        filepath = os.path.join(settings.LD_ASSET_FOLDER, filename)
        with open(filepath, "w") as f:
            f.write(f"<html>{MARKER}-asset-content</html>")
        return self.setup_asset(
            bookmark=bookmark, file=filename, display_name=f"Snapshot {bookmark.id}"
        )

    def test_public_sharing_without_sharing_combo(self):
        results = {}

        # --- Victim: enable_public_sharing=True, enable_sharing=False ---
        # Direct model/profile save via setup_user (helpers.py:282-284).
        victim = self.setup_user(
            name="victim157", enable_sharing=False, enable_public_sharing=True
        )
        results["victim_enable_sharing"] = bool(victim.profile.enable_sharing)
        results["victim_enable_public_sharing"] = bool(
            victim.profile.enable_public_sharing
        )
        results["victim_config_via"] = "direct_profile_save_setup_user_not_ui"

        bookmark = self.setup_bookmark(
            user=victim,
            shared=True,
            title=f"{MARKER}-title",
            description=f"{MARKER}-desc",
            notes=f"{MARKER}-notes",
            url="https://example.com/zzmarker157",
        )
        asset = self._setup_asset_with_marker(bookmark)

        # --- Anon: shared list WITHOUT details (should hide it) ---
        self.client.logout()
        response = self.client.get(reverse("linkding:bookmarks.shared"))
        results["combo_anon_list_status"] = response.status_code
        results["combo_anon_list_contains_marker"] = MARKER in self._content(response)
        results["combo_list_hidden"] = not results["combo_anon_list_contains_marker"]

        # --- Anon: details modal on shared page ---
        response = self.client.get(
            reverse("linkding:bookmarks.shared") + f"?details={bookmark.id}"
        )
        content = self._content(response)
        results["combo_details_status"] = response.status_code
        results["combo_details_has_modal"] = self._has_details_modal(response)
        results["combo_details_contains_marker"] = MARKER in content

        # --- Anon: asset view + reader view ---
        response = self.client.get(reverse("linkding:assets.view", args=[asset.id]))
        results["combo_asset_view_status"] = response.status_code
        results["combo_asset_view_contains_marker"] = (
            f"{MARKER}-asset-content" in self._content(response)
        )

        response = self.client.get(reverse("linkding:assets.read", args=[asset.id]))
        results["combo_asset_read_status"] = response.status_code
        results["combo_asset_read_contains_marker"] = (
            f"{MARKER}-asset-content" in self._content(response)
        )

        # --- Control: same profile, shared=False bookmark -> anon denied ---
        private_bookmark = self.setup_bookmark(
            user=victim,
            shared=False,
            title=f"{MARKER}-private-title",
            url="https://example.com/zzmarker157-private",
        )
        private_asset = self._setup_asset_with_marker(private_bookmark)
        response = self.client.get(
            reverse("linkding:bookmarks.shared") + f"?details={private_bookmark.id}"
        )
        results["control_unshared_details_has_modal"] = self._has_details_modal(response)
        results["control_unshared_details_status"] = response.status_code
        response = self.client.get(
            reverse("linkding:assets.view", args=[private_asset.id])
        )
        results["control_unshared_asset_view_status"] = response.status_code
        results["control_unshared_asset_contains_marker"] = (
            f"{MARKER}-asset-content" in self._content(response)
        )

        # --- Control: other authenticated user cannot delete victim bookmark ---
        other = self.setup_user(name="other157")
        self.client.force_login(other)
        response = self.client.post(
            reverse("linkding:bookmarks.index.action"), {"remove": bookmark.id}
        )
        results["other_user_delete_status"] = response.status_code
        results["other_user_bookmark_still_exists"] = Bookmark.objects.filter(
            id=bookmark.id
        ).exists()

        # --- Sanity: flip enable_sharing=True (direct save) -> anon list shows it ---
        victim.profile.enable_sharing = True
        victim.profile.save()
        self.client.logout()
        response = self.client.get(reverse("linkding:bookmarks.shared"))
        results["sanity_after_enable_sharing_list_contains_marker"] = (
            MARKER in self._content(response)
        )

        # --- Reachability probe: crafted POST to settings update (no JS) ---
        # Server-side UserProfileForm has no clean() coupling public->sharing.
        # Recorded, not asserted as core bug: main combo above is direct-save.
        try:
            craft_user = self.setup_user(
                name="craft157", enable_sharing=False, enable_public_sharing=False
            )
            self.client.force_login(craft_user)
            form_data = {
                "update_profile": "",
                "theme": UserProfile.THEME_AUTO,
                "bookmark_date_display": UserProfile.BOOKMARK_DATE_DISPLAY_RELATIVE,
                "bookmark_description_display": UserProfile.BOOKMARK_DESCRIPTION_DISPLAY_INLINE,
                "bookmark_description_max_lines": 1,
                "bookmark_link_target": UserProfile.BOOKMARK_LINK_TARGET_BLANK,
                "web_archive_integration": UserProfile.WEB_ARCHIVE_INTEGRATION_DISABLED,
                "enable_sharing": False,
                "enable_public_sharing": True,
                "enable_favicons": False,
                "enable_preview_images": False,
                "enable_automatic_html_snapshots": True,
                "tag_search": UserProfile.TAG_SEARCH_STRICT,
                "tag_grouping": UserProfile.TAG_GROUPING_ALPHABETICAL,
                "display_url": False,
                "display_view_bookmark_action": True,
                "display_edit_bookmark_action": True,
                "display_archive_bookmark_action": True,
                "display_remove_bookmark_action": True,
                "permanent_notes": False,
                "custom_css": "",
                "auto_tagging_rules": "",
                "items_per_page": "30",
                "sticky_pagination": False,
                "collapse_side_panel": False,
                "hide_bundles": False,
                "legacy_search": False,
            }
            response = self.client.post(
                reverse("linkding:settings.update"), form_data
            )
            craft_user.profile.refresh_from_db()
            results["crafted_post_status"] = response.status_code
            results["crafted_post_enable_sharing"] = bool(
                craft_user.profile.enable_sharing
            )
            results["crafted_post_enable_public_sharing"] = bool(
                craft_user.profile.enable_public_sharing
            )
            results["crafted_post_creates_combo"] = bool(
                craft_user.profile.enable_public_sharing
                and not craft_user.profile.enable_sharing
            )
        except Exception as exc:  # recorded probe-does-not-break main verdict
            results["crafted_post_error"] = f"{type(exc).__name__}: {exc}"
            results["crafted_post_creates_combo"] = False

        # --- Summary booleans ---
        results["candidate_confirmed"] = bool(
            results.get("combo_details_has_modal")
            and results.get("combo_details_contains_marker")
            and results.get("combo_asset_view_contains_marker")
            and results.get("combo_list_hidden")
        )
        print("AGENT157_RESULTS " + json.dumps(results, sort_keys=True))

        # Core assertions: divergence + controls + sanity
        self.assertFalse(results["victim_enable_sharing"])
        self.assertTrue(results["victim_enable_public_sharing"])
        self.assertTrue(results["combo_details_has_modal"])
        self.assertTrue(results["combo_details_contains_marker"])
        self.assertEqual(results["combo_asset_view_status"], 200)
        self.assertTrue(results["combo_asset_view_contains_marker"])
        self.assertEqual(results["combo_asset_read_status"], 200)
        self.assertTrue(results["combo_asset_read_contains_marker"])
        self.assertTrue(results["combo_list_hidden"])
        self.assertFalse(results["control_unshared_details_has_modal"])
        self.assertEqual(results["control_unshared_asset_view_status"], 404)
        self.assertFalse(results["control_unshared_asset_contains_marker"])
        self.assertEqual(results["other_user_delete_status"], 404)
        self.assertTrue(results["other_user_bookmark_still_exists"])
        self.assertTrue(results["sanity_after_enable_sharing_list_contains_marker"])
        self.assertTrue(results["candidate_confirmed"])
