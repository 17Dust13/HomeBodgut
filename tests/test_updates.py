import unittest

from budget.updates import (
    INSTALLER_NAME,
    UpdateError,
    UpdateRelease,
    parse_latest_release,
)


def release_payload(tag="v1.0.1", url=None, digest=None):
    asset = {
        "name": INSTALLER_NAME,
        "browser_download_url": url or (
            "https://github.com/17Dust13/HomeBodgut/releases/download/"
            f"{tag}/{INSTALLER_NAME}"
        ),
        "size": 1024,
    }
    if digest is not None:
        asset["digest"] = digest
    return {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "assets": [asset],
    }


class UpdateReleaseTests(unittest.TestCase):
    def test_detects_new_release_and_reads_digest(self):
        digest = "a" * 64

        update = parse_latest_release(
            release_payload(digest=f"sha256:{digest}"), "1.0.0")

        self.assertEqual(update, UpdateRelease(
            "1.0.1",
            "https://github.com/17Dust13/HomeBodgut/releases/download/"
            f"v1.0.1/{INSTALLER_NAME}",
            1024,
            digest,
        ))

    def test_does_not_offer_current_or_older_version(self):
        self.assertIsNone(parse_latest_release(release_payload("v1.0.0"), "1.0.0"))
        self.assertIsNone(parse_latest_release(release_payload("v0.9.9"), "1.0.0"))

    def test_rejects_installer_from_untrusted_location(self):
        payload = release_payload(url="https://example.com/HomeBudget-Setup.exe")

        with self.assertRaises(UpdateError):
            parse_latest_release(payload, "1.0.0")

    def test_rejects_invalid_digest(self):
        payload = release_payload(digest="sha256:bad")

        with self.assertRaises(UpdateError):
            parse_latest_release(payload, "1.0.0")

    def test_requires_github_sha256_digest(self):
        with self.assertRaises(UpdateError):
            parse_latest_release(release_payload(), "1.0.0")


if __name__ == "__main__":
    unittest.main()
