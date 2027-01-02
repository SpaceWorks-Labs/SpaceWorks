from unittest import TestCase

from rest_framework.exceptions import ValidationError

from apps.card_designs import badge_format, badge_import


class BadgeInputTests(TestCase):
    def test_finite_dimensions_and_text_size_are_clamped(self):
        settings = badge_format.normalize({
            "widthMm": 1e308, "heightMm": -1e308, "elementTextSizes": {"header": 1e308},
        })
        self.assertEqual((settings["widthMm"], settings["heightMm"]), (300.0, 40.0))
        self.assertEqual(settings["elementTextSizes"]["header"], 48.0)

    def test_integer_outside_float_range_uses_default_dimensions(self):
        settings = badge_format.normalize({"widthMm": 10**400})
        self.assertEqual(settings["widthMm"], badge_format.default_settings()["widthMm"])

    def test_field_limit_keeps_the_first_distinct_supported_keys(self):
        first_keys = [f"answer_{index}" for index in range(badge_format.PRINT_FIELD_MAX)]
        settings = badge_format.normalize({"printFieldKeys": ["", *first_keys, *first_keys, "later"]})
        self.assertEqual(settings["printFieldKeys"], first_keys)

    def test_invalid_file_text_returns_the_existing_field_error(self):
        for content in ("\ud800", "[" * 2000 + "0" + "]" * 2000):
            with self.subTest(length=len(content)):
                with self.assertRaises(ValidationError) as caught:
                    badge_import.parse(content)
                self.assertEqual((caught.exception.status_code, caught.exception.get_codes()), (400, {"file": "invalid"}))
