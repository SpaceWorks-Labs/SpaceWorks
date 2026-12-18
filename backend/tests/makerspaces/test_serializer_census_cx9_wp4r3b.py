"""Live serializer declarations: every numeric bound and every choice rejects exactly."""
import ast
import importlib
from decimal import Decimal
from pathlib import Path

import pytest
from rest_framework import serializers

from tests.makerspaces.test_route_admission_census_cx9_wp4r3b import owns
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_organizations]
APPS = Path(__file__).resolve().parents[2] / "apps"


def definitions(area):
    """Read declarations, not a manually maintained list of serializer names/fields."""
    roots = ("organizations",) if area == "organizations" else (
        "makerspaces", "admin_api", "card_designs", "id_programmes")
    for root in roots:
        for path in sorted((APPS / root).glob("*.py")):
            module_name = "apps." + root + "." + path.stem
            if area != "organizations" and not owns(module_name):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            imports_drf = any(isinstance(node, ast.ImportFrom) and
                              (node.module or "").startswith("rest_framework") for node in tree.body)
            names = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
            if not imports_drf or not names:
                continue
            module = importlib.import_module(module_name)
            for name in names:
                cls = getattr(module, name)
                if isinstance(cls, type) and issubclass(cls, serializers.BaseSerializer):
                    yield module_name + "." + name, cls


def fields(serializer, prefix=""):
    for name, field in serializer.fields.items():
        if field.read_only:
            continue
        label = prefix + name
        if isinstance(field, serializers.BaseSerializer):
            child = field.child if isinstance(field, serializers.ListSerializer) else field
            yield from fields(child, label + ".")
        elif isinstance(field, serializers.ListField):
            yield label + "[]", field.child
        else:
            yield label, field


@pytest.mark.parametrize("area", ["membership", "organizations"])
def test_every_declared_choice_has_exact_invalid_choice_refusal(area):
    visited = set()
    for name, cls in definitions(area):
        for path, field in fields(cls()):
            if not isinstance(field, serializers.ChoiceField):
                continue
            sentinel = "CX9-invalid-choice-工房"
            assert sentinel not in field.choices
            with no_domain_writes(), pytest.raises(serializers.ValidationError) as refused:
                field.run_validation(sentinel)
            assert (refused.value.status_code, refused.value.get_codes()) == (400, ["invalid_choice"]), (name, path)
            visited.add((name, path))
    assert visited, "Discovery must not silently lose the area's serializer choice census"


@pytest.mark.parametrize("area", ["membership", "organizations"])
def test_every_numeric_field_rejects_minimum_minus_one_and_maximum_plus_one(area):
    visited = set()
    for name, cls in definitions(area):
        for path, field in fields(cls()):
            numeric = isinstance(field, (serializers.IntegerField, serializers.FloatField, serializers.DecimalField))
            declared = any(getattr(field, bound, None) is not None for bound in ("min_value", "max_value"))
            if not declared:
                continue
            assert numeric, (name, path, "Add a numeric-bound case for this new field type", type(field))
            for bound, direction in (("min_value", -1), ("max_value", 1)):
                value = getattr(field, bound, None)
                if value is None:
                    continue
                value = Decimal(str(value)) + direction
                payload = str(value) if isinstance(field, serializers.DecimalField) else int(value)
                with no_domain_writes(), pytest.raises(serializers.ValidationError) as refused:
                    field.run_validation(payload)
                assert (refused.value.status_code, refused.value.get_codes()) == (400, [bound]), (name, path, bound)
                visited.add((name, path, bound))
    assert visited, "Every discovered numeric bound must have an exact outside-bound case"
