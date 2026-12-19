from datetime import date, datetime
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QApplication

from core.utils import (
    app_logo_path,
    app_logo_relative_path,
    build_app_icon,
    is_holiday_season,
)


class HolidayLogoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_holiday_season_covers_december_through_jan_5(self):
        self.assertTrue(is_holiday_season(date(2026, 12, 1)))
        self.assertTrue(is_holiday_season(date(2026, 12, 12)))
        self.assertTrue(is_holiday_season(date(2026, 12, 25)))
        self.assertTrue(is_holiday_season(date(2026, 12, 31)))
        self.assertTrue(is_holiday_season(date(2027, 1, 1)))
        self.assertTrue(is_holiday_season(date(2027, 1, 5)))
        self.assertTrue(is_holiday_season(datetime(2026, 12, 20, 14, 30)))

        self.assertFalse(is_holiday_season(date(2026, 11, 30)))
        self.assertFalse(is_holiday_season(date(2027, 1, 6)))
        self.assertFalse(is_holiday_season(date(2026, 7, 15)))

    def test_app_logo_relative_path_switches_between_holiday_and_regular(self):
        self.assertEqual(
            app_logo_relative_path(date(2026, 12, 12)),
            os.path.join("assets", "icons", "logo-holiday.png"),
        )
        self.assertEqual(
            app_logo_relative_path(date(2026, 6, 1)),
            os.path.join("assets", "icons", "logo.png"),
        )

    def test_app_logo_path_resolves_existing_holiday_asset(self):
        resolved = app_logo_path(date(2026, 12, 25))
        self.assertTrue(resolved.endswith(os.path.join("assets", "icons", "logo-holiday.png")))
        self.assertTrue(os.path.isfile(resolved))

    def test_app_logo_path_falls_back_to_regular_logo_when_holiday_missing(self):
        with patch("core.utils.os.path.exists", return_value=False):
            resolved = app_logo_path(date(2026, 12, 25))
        self.assertTrue(resolved.endswith(os.path.join("assets", "icons", "logo.png")))

    def test_build_app_icon_provides_standard_taskbar_sizes(self):
        icon = build_app_icon(current_date=date(2026, 12, 25))
        self.assertFalse(icon.isNull())
        sizes = {(s.width(), s.height()) for s in icon.availableSizes()}
        for expected in ((16, 16), (24, 24), (32, 32), (48, 48), (256, 256)):
            self.assertIn(expected, sizes)
            self.assertEqual(icon.pixmap(QSize(*expected)).size(), QSize(*expected))


if __name__ == "__main__":
    unittest.main()
