"""Request-schema and field census for every evidence-admin input operation."""
import ast
import importlib
import inspect
import textwrap

import pytest
from rest_framework import serializers

from apps.evidence import urls
from tests.modules.switch_matrix_helpers import _methods

pytestmark = pytest.mark.area_evidence_uploads


def request_schemas():
    result = {}
    for entry in urls.urlpatterns:
        for method in sorted(_methods(entry.callback)):
            function = getattr(entry.callback.cls, method.lower())
            module = importlib.import_module(function.__module__)
            tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
            requests = [keyword.value for node in ast.walk(tree) if isinstance(node, ast.Call)
                        and ast.unparse(node.func) == "extend_schema"
                        for keyword in node.keywords if keyword.arg == "request"]
            if requests:
                assert len(requests) == 1 and isinstance(requests[0], ast.Name)
                result[(entry.name, method)] = getattr(module, requests[0].id)
    return result


SCHEMAS = request_schemas()
FIELDS = [(operation, name, field) for operation, schema in SCHEMAS.items()
          for name, field in schema().fields.items() if not field.read_only]
SUPPORTED = (serializers.IntegerField, serializers.CharField,
             serializers.ChoiceField, serializers.BooleanField)


def test_each_live_input_operation_and_field_type_has_a_reviewed_case():
    assert set(SCHEMAS) == {("evidence-upload-url", "POST"),
                            ("evidence-retention-policy", "PATCH"),
                            ("evidence-retention-preview", "POST")}
    assert {key: set(schema().fields) for key, schema in SCHEMAS.items()} == {
        ("evidence-upload-url", "POST"): {"size", "evidence_type", "content_type", "size_bytes"},
        ("evidence-retention-policy", "PATCH"): {"object_retention_days", "abandoned_upload_cleanup_enabled",
                                               "abandoned_upload_retention_days"},
        ("evidence-retention-preview", "POST"): {"limit", "object_retention_days"},
    }
    assert all(isinstance(field, SUPPORTED) for _, _, field in FIELDS)


@pytest.mark.parametrize("operation,name,field", FIELDS,
                         ids=["%s:%s:%s" % (*operation, name) for operation, name, _ in FIELDS])
def test_every_input_field_rejects_structured_hostile_values_with_exact_code(operation, name, field):
    with pytest.raises(serializers.ValidationError) as failure:
        field.run_validation({"attack": "../<script>عُدّة🔧</script>"})
    expected = "invalid_choice" if isinstance(field, serializers.ChoiceField) else "invalid"
    assert failure.value.get_codes() == [expected]
    assert failure.value.status_code == 400


BOUNDS = [(operation, name, field, attr, direction)
          for operation, name, field in FIELDS if isinstance(field, serializers.IntegerField)
          for attr, direction in (("min_value", -1), ("max_value", 1))
          if getattr(field, attr, None) is not None]


@pytest.mark.parametrize("operation,name,field,attr,direction", BOUNDS,
                         ids=["%s:%s:%s:%s" % (*op, name, attr) for op, name, _, attr, _ in BOUNDS])
def test_every_declared_numeric_boundary_accepts_the_edge_and_refuses_one_beyond(operation, name, field, attr, direction):
    boundary = getattr(field, attr)
    assert field.run_validation(boundary) == boundary
    with pytest.raises(serializers.ValidationError) as failure:
        field.run_validation(boundary + direction)
    assert failure.value.status_code == 400
    assert failure.value.get_codes() == [attr]


@pytest.mark.parametrize("operation,name,field", FIELDS,
                         ids=["%s:%s:%s" % (*operation, name) for operation, name, _ in FIELDS])
def test_every_input_field_has_exact_null_and_required_semantics(operation, name, field):
    if field.allow_null:
        assert field.run_validation(None) is None
    else:
        with pytest.raises(serializers.ValidationError) as failure:
            field.run_validation(None)
        assert (failure.value.status_code, failure.value.get_codes()) == (400, ["null"])
    if field.required:
        with pytest.raises(serializers.ValidationError) as failure:
            field.run_validation(serializers.empty)
        assert (failure.value.status_code, failure.value.get_codes()) == (400, ["required"])
