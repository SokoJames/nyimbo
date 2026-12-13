from datetime import date, datetime
import os
import unittest
from unittest.mock import patch

from core.utils import (
    app_logo_path,
    app_logo_relative_path,
    is_holiday_season,
)


class HolidayLogoTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
