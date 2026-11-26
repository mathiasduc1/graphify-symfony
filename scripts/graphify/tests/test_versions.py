import json
import unittest

from codegraph.versions import VERIFIED_MINORS, dependency_injection_version, version_warning


def lock(*packages, dev=()):
    return json.dumps({"packages": [{"name": n, "version": v} for n, v in packages], "packages-dev": [{"name": n, "version": v} for n, v in dev]})


class VersionTest(unittest.TestCase):
    def test_version_from_lock(self):
        self.assertEqual("v8.1.12", dependency_injection_version(lock(("symfony/console", "v8.1.12"), ("symfony/dependency-injection", "v8.1.12"))))

    def test_version_from_dev_packages(self):
        self.assertEqual("v7.4.24", dependency_injection_version(lock(dev=[("symfony/dependency-injection", "v7.4.24")])))

    def test_no_dependency_injection_in_lock(self):
        self.assertIsNone(dependency_injection_version(lock(("symfony/console", "v8.1.12"))))

    def test_verified_version_is_silent(self):
        self.assertEqual(("7.4", "8.1"), VERIFIED_MINORS)
        self.assertIsNone(version_warning("v8.1.12"))
        self.assertIsNone(version_warning("7.4.24"))

    def test_unverified_version_warns(self):
        warning = version_warning("v8.2.0")
        self.assertIn("8.2", warning)
        self.assertIn("7.4, 8.1", warning)
        self.assertTrue(warning.startswith("warning: "))

    def test_unknown_version_warns(self):
        self.assertIn("could not be read", version_warning(None))


if __name__ == "__main__":
    unittest.main()
