"""Decision 581: input applicability is a checked contract, never a skip.

An absent schema alone is insufficient: raw bodies and helpers receiving the
request still require an adapter. Source inspection is conservative on purpose.
"""
import ast
from dataclasses import dataclass

from rest_framework import serializers
from tests.census.adapters.d01_source import request_reads, source


@dataclass(frozen=True)
class InputContract:
    kind: str
    variants: tuple = ()
    errors: tuple = ()


def empty_projection(method):
    """Recognize a strict empty decoder, not a data-dependent dispatcher.

    Every returned value must be the unchanged ordinary DRF empty projection.
    Unknown code/returns/mutations keep their input obligation.
    """
    try:
        tree = source(method)
    except (OSError, TypeError):
        return False
    ordinary = "super().to_internal_value(data)"
    assignments = [node for node in ast.walk(tree) if isinstance(node, ast.Assign)]
    projected = {target.id for node in assignments if ast.unparse(node.value) == ordinary
                 for target in node.targets if isinstance(target, ast.Name)}
    returns = [node.value for node in ast.walk(tree) if isinstance(node, ast.Return)]
    if not returns or any(ast.unparse(value) != ordinary and
                          not (isinstance(value, ast.Name) and value.id in projected) for value in returns):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Delete):
            return False
        if isinstance(node, ast.Subscript) and ast.unparse(node.value) == "data":
            return False
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "data" and node.attr != "keys":
                return False  # A hidden data.get('mode') is still input.
            if node.value.id == "self" and node.attr != "fields":
                return False
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(ast.unparse(target).split(".")[0].split("[")[0] in projected for target in targets):
                if not isinstance(node, ast.Assign) or ast.unparse(node.value) != ordinary:
                    return False
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if ast.unparse(node.func.value) in projected:
                return False
        if isinstance(node, ast.Call) and any(ast.unparse(arg) in projected
                                              for arg in [*node.args, *(item.value for item in node.keywords)]):
            return False
        if isinstance(node, ast.Call) and any(ast.unparse(arg) == "data" for arg in node.args):
            if ast.unparse(node) != ordinary and ast.unparse(node.func) not in {"set", "isinstance", "type"}:
                return False
    return True


def has_fields(variant):
    from tests.census.input_inventory_census_D09 import instantiate
    root = instantiate(variant)
    if isinstance(root, serializers.ListSerializer):
        # Even empty children accept a collection with cardinality boundaries.
        return True
    if any(not field.read_only for field in root.fields.values()):
        return True
    # A fieldless dispatcher can still accept arbitrary structured input:
    # ClaimReviewCommand selects a populated serializer by data['mode'].
    # Such overrides need a semantic adapter, not a false boundary-N/A claim.
    for owner in type(root).__mro__:
        if owner is serializers.Serializer:
            break
        method = owner.__dict__.get("to_internal_value")
        if method is not None and not empty_projection(method):
            return True
    return False


def classify(operation):
    from tests.census.inventory_census_D01 import schemas

    if not hasattr(operation.callback, "cls"):
        return InputContract("non_drf")
    variants, errors = schemas(operation)
    if errors == (("request_schema", "no_input"),):
        # Recheck all discovered handler serializers. A newly added field turns
        # this into an input operation, not a silently stale N/A classification.
        if any(has_fields(variant) for _name, variant in variants):
            return InputContract("input", variants)
        return InputContract("no_input", variants)
    if not errors and variants and not any(has_fields(value) for _name, value in variants):
        return InputContract("no_input", variants)
    return InputContract("input", variants, errors)


def assert_no_input(contract):
    assert contract.kind == "no_input"
    assert contract.errors == ()
    assert all(not has_fields(variant) for _name, variant in contract.variants)
    from tests.census.input_inventory_census_D09 import instantiate
    from rest_framework.exceptions import ValidationError
    for _name, variant in contract.variants:
        root = instantiate(variant, data={})
        assert root.to_internal_value({}) == {}
        if type(root).to_internal_value is not serializers.Serializer.to_internal_value:
            # Pin the strict-empty shape as behaviour too (decision 581).
            import pytest
            with pytest.raises(ValidationError) as failure:
                root.to_internal_value({"__census_d01_unexpected__": True})
            assert failure.value.status_code == 400
            # Decision 494(2): the typed error code is DRF's own code, so the wire
            # contract is (400, invalid). Where a strict decoder files the refusal
            # (per key, non_field_errors, a nested envelope) is not decided, so
            # every leaf code must be exactly "invalid" and at least one exists.
            leaves = leaf_codes(failure.value.get_codes())
            assert leaves and set(leaves) == {"invalid"}, failure.value.get_codes()


def leaf_codes(codes):
    if isinstance(codes, dict):
        return [leaf for value in codes.values() for leaf in leaf_codes(value)]
    if isinstance(codes, (list, tuple)):
        return [leaf for value in codes for leaf in leaf_codes(value)]
    return [codes]
