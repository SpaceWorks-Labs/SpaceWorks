"""SECURITY-REVIEW-JOIN F-1: the form-pattern ReDoS guard only sees nested quantifiers.

Overlapping alternation under a quantifier backtracks exponentially too, and `re.fullmatch` runs it on the web worker
against member input. Each of these must be refused at schema-save time; today they are accepted (test FAILS).
"""
import pytest
from django.core.exceptions import ValidationError as SchemaError

from apps.forms_schema import validate_form_schema


def form(pattern):
    question = {"id": "x", "type": "short_text", "label": "X", "required": False, "pattern": pattern}
    return {"schema_version": 2, "form_id": "f", "revision": 1, "questions": [question]}


@pytest.mark.parametrize("pattern", ["^(a|aa)+$", "(a|a)*b", "(x|xx|xxx)+y", "^(a|a?)+$"])
def test_overlapping_alternation_patterns_are_refused(pattern):
    with pytest.raises(SchemaError):
        validate_form_schema(form(pattern))
