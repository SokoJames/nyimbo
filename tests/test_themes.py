import re
import unittest

from config.themes import THEMES


class ThemePaletteTests(unittest.TestCase):
    def test_all_theme_colors_are_neutral_grayscale(self):
        for theme_name, theme in THEMES.items():
            for key, color in theme.items():
                with self.subTest(theme=theme_name, color=key):
                    self.assertIsNotNone(re.fullmatch(r"#[0-9a-fA-F]{6}", color))
                    red, green, blue = (
                        int(color[index:index + 2], 16)
                        for index in (1, 3, 5)
                    )
                    self.assertEqual(red, green)
                    self.assertEqual(green, blue)


if __name__ == "__main__":
    unittest.main()
