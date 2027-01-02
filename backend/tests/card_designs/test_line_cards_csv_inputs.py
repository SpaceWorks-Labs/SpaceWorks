from unittest import TestCase

from rest_framework.exceptions import ValidationError

from apps.card_designs import csv_merge


class CsvMergeInputTests(TestCase):
    def test_invalid_unicode_is_a_csv_field_error(self):
        with self.assertRaises(ValidationError) as caught:
            csv_merge.parse("name\n\ud800")
        self.assertEqual((caught.exception.status_code, caught.exception.get_codes()), (400, {"csv": "invalid"}))
