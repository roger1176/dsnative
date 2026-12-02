from io import BytesIO
import json
import unittest
from unittest.mock import patch
from urllib.error import URLError

from dsnative.updates import INSTALLER, check_for_update, newer_release, release_page


def release(tag, *, draft=False, asset=INSTALLER, state="uploaded"):
    return {"tag_name": tag, "draft": draft, "assets": [{"name": asset, "state": state}]}


class UpdateTests(unittest.TestCase):
    def test_picks_highest_version_with_a_published_windows_setup(self):
        releases = [
            release("v0.2.0"),
            release("v9.0.0", draft=True),
            release("v8.0.0", asset="Source.zip"),
            release("v7.0.0", state="new"),
            release("6.0.0"),
            release("v0.10.0"),
            release("v0.9.0"),
        ]
        self.assertEqual(newer_release(releases, "0.1.0"), "0.10.0")

    def test_ignores_current_version_and_invalid_tags(self):
        releases = [release("v0.1.0"), release("v0.0.9"), release("experimental"), release({"bad": 2})]
        self.assertIsNone(newer_release(releases, "0.1.0"))
        self.assertIsNone(newer_release({"message": "unavailable"}, "0.1.0"))

    def test_opens_the_canonical_release_page_and_ignores_invalid_versions(self):
        self.assertEqual(release_page("0.10.0"), "https://github.com/roger1176/dsnative/releases/tag/v0.10.0")
        self.assertIsNone(release_page("https://example.com/download"))
        self.assertIsNone(release_page(None))

    @patch("dsnative.updates.urlopen")
    def test_checks_official_repository_with_bounded_connection_timeout(self, open_url):
        open_url.return_value = BytesIO(json.dumps([release("v1.0.0")]).encode())
        self.assertEqual(check_for_update(), "1.0.0")
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.github.com/repos/roger1176/dsnative/releases?per_page=20")
        self.assertEqual(open_url.call_args.kwargs["timeout"], 5)

    @patch("dsnative.updates.urlopen", side_effect=URLError("offline"))
    def test_offline_check_returns_without_a_notification(self, _open_url):
        self.assertIsNone(check_for_update())
