"""Malformed editor inputs must become typed validation errors."""

from unittest import TestCase
from unittest.mock import patch

from rest_framework.exceptions import ValidationError

from apps.forms_schema.submission import validate_submission


def question(qid, kind, **configuration):
    return {"id": qid, "type": kind, "label": qid, "required": False, **configuration}


def schema(questions, **configuration):
    return {"schema_version": 2, "form_id": "test", "revision": 1, "questions": questions, **configuration}


class FormValidationTests(TestCase):
    def assert_invalid(self, form, code="invalid_form_schema", *, context=None):
        with self.assertRaises(ValidationError) as caught:
            validate_submission(schema=form, payload={}, context=context)
        self.assertEqual((caught.exception.status_code, caught.exception.detail["code"]), (400, code))

    def test_file_schema_rejects_non_string_mime(self):
        form = schema([question("file", "file", sensitive=True, file={
            "purpose": "application_form_file", "max_files": 1, "max_bytes_each": 100, "mime_types": [[]],
        })])
        self.assert_invalid(form, context="application")

    def test_number_condition_rejects_nonfinite_operand(self):
        for operand in (float("inf"), 10**400):
            with self.subTest(operand=operand):
                form = schema([
                    question("score", "number"),
                    question("note", "short_text", show_if={"field_id": "score", "op": "gte", "value": operand}),
                ])
                self.assert_invalid(form, "invalid_condition")

    def test_section_anchor_must_be_a_question_id(self):
        form = schema([question("note", "short_text")], sections=[{"id": "intro", "before": [], "heading": "Intro"}])
        self.assert_invalid(form)

    def test_section_image_refuses_urls_the_parser_cannot_validate(self):
        for url in ("https://[invalid", "https://example.org:70000/image.png"):
            with self.subTest(url=url):
                form = schema([question("note", "short_text")], sections=[
                    {"id": "photo", "before": "note", "kind": "image", "image_url": url, "alt": "Photo"},
                ])
                self.assert_invalid(form)

    def test_pattern_compilation_overflow_is_a_validation_error(self):
        form = schema([question("name", "short_text", pattern="name")])
        with patch("apps.forms_schema.types_extra.re.compile", side_effect=OverflowError):
            self.assert_invalid(form)

    def test_quiz_feedback_length_is_validated_in_the_schema_boundary(self):
        form = schema([question("answer", "yes_no", quiz={
            "points": 1, "correct": True, "feedback_correct": "a" * 501,
        })])
        self.assert_invalid(form, "invalid_quiz", context="quiz")

    def test_pattern_matching_keeps_a_time_limit(self):
        from apps.forms_schema.pattern_safety import safe_fullmatch

        with patch("apps.forms_schema.pattern_safety.regex.fullmatch", side_effect=TimeoutError) as match:
            self.assertFalse(safe_fullmatch("name", "name"))
        match.assert_called_once_with("name", "name", timeout=1.0)
