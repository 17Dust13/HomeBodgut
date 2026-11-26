import json
import tempfile
import unittest
from pathlib import Path

from budget.ui.widgets import (
    DEFAULT_HEADER_TITLE,
    load_appearance,
    save_appearance,
)


class AppearanceSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "appearance.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_loads_legacy_theme_file_with_defaults(self):
        self.path.write_text(json.dumps({"theme": "pink"}), encoding="utf-8")

        appearance = load_appearance(self.path)

        self.assertEqual(appearance["theme"], "pink")
        self.assertEqual(appearance["header_title"], DEFAULT_HEADER_TITLE)
        self.assertEqual(appearance["colors"], {})

    def test_sanitizes_custom_values_and_round_trips_settings(self):
        self.path.write_text(json.dumps({
            "theme": "dark",
            "colors": {"bg": "#abcdef", "button_bg": "not-a-color", "other": "#000000"},
            "font_size": 30,
            "header_title": "  My budget  ",
        }), encoding="utf-8")

        appearance = load_appearance(self.path)
        self.assertEqual(appearance["colors"], {"bg": "#abcdef"})
        self.assertEqual(appearance["font_size"], 24)
        self.assertEqual(appearance["header_title"], "My budget")

        save_appearance(self.path, appearance)
        self.assertEqual(load_appearance(self.path), appearance)


if __name__ == "__main__":
    unittest.main()
