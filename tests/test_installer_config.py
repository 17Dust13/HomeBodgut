import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from budget import config


class FrozenAppDataDirectoryTests(unittest.TestCase):
    def test_frozen_app_uses_per_user_data_directory(self):
        with tempfile.TemporaryDirectory() as appdata:
            with patch.dict(os.environ, {"APPDATA": appdata}, clear=True), \
                    patch.object(config.sys, "frozen", True, create=True):
                self.assertEqual(
                    config._resolve_data_dir(),
                    Path(appdata) / "HomeBudget",
                )

    def test_explicit_data_directory_overrides_frozen_default(self):
        with tempfile.TemporaryDirectory() as appdata, \
                tempfile.TemporaryDirectory() as custom_data:
            with patch.dict(os.environ, {
                "APPDATA": appdata,
                "HOME_BUDGET_DATA": custom_data,
            }, clear=True), patch.object(config.sys, "frozen", True, create=True):
                self.assertEqual(config._resolve_data_dir(), Path(custom_data))


if __name__ == "__main__":
    unittest.main()
