"""Finite table-helper plans. No persistence/authority wrapper is inferred tested."""
from dataclasses import dataclass
from functools import lru_cache
from importlib import import_module
import inspect

from django.db import models
from rest_framework.exceptions import APIException

from tests.census.generated_source_census_D10 import SourceGap, definitions, table_shape
from tests.census.generated_source_census_D11 import reference

PROOF = "test_generated_tables_census_D10.py::test_every_source_proven_table_pair"


@dataclass(frozen=True)
class Plan:
    key: str
    function: object
    model: object
    field: str
    edges: frozenset
    error: object


def compile_plan(key, definition):
    field, table_node, error_node = table_shape(definition.node)
    if definition.parents:
        raise SourceGap(f"{definition.location}: nested helper needs its lexical invocation world")
    module = import_module(definition.module)
    function = getattr(module, definition.node.name)
    if not inspect.isfunction(function) or hasattr(function, "__wrapped__"):
        raise SourceGap(f"{definition.location}: owning undecorated function required")
    table = reference(table_node, vars(module))
    error = reference(error_node, vars(module))
    if (not isinstance(table, (set, frozenset)) or not table or not inspect.isclass(error)
            or not issubclass(error, APIException) or error.status_code != 409
            or error.default_code != "invalid_transition"):
        raise SourceGap(f"{definition.location}: finite edges and typed 409/invalid_transition required")
    # Bind the table to exactly one model from its actual TextChoices enum types.
    enum_types = {type(value) for edge in table if isinstance(edge, tuple) for value in edge}
    candidates = set()
    for value in vars(module).values():
        if inspect.isclass(value) and issubclass(value, models.Model) and not value._meta.abstract:
            column = next((item for item in value._meta.fields if item.name == field), None)
            if column is not None and column.choices and any(
                    getattr(value, name, None) in enum_types for name in ("Status", "State")):
                candidates.add(value)
    if len(candidates) != 1:
        raise SourceGap(f"{definition.location}: one enum-bound concrete model required")
    model = candidates.pop()
    states = {value for value, _label in model._meta.get_field(field).flatchoices}
    if not all(isinstance(edge, tuple) and len(edge) == 2 and set(edge) <= states for edge in table):
        raise SourceGap(f"{definition.location}: every table edge must use the bound field's live choices")
    if model.__setattr__ is not models.Model.__setattr__:
        raise SourceGap(f"{definition.location}: custom attribute assignment needs its effect projection")
    from django.db.models.query_utils import DeferredAttribute
    if type(inspect.getattr_static(model, field)) is not DeferredAttribute:
        raise SourceGap(f"{definition.location}: custom field descriptor needs its effect projection")
    return Plan(key, function, model, field, frozenset(table), error)


@lru_cache(maxsize=1)
def inventory():
    plans, gaps = {}, {}
    for key, definition in definitions().items():
        try:
            # The syntactic prefilter avoids importing unrelated optional apps.
            table_shape(definition.node)
            plans[key] = compile_plan(key, definition)
        except SourceGap as error:
            gaps[key] = f"{definition.location}: {error}"
    assert set(plans).isdisjoint(gaps)
    assert set(plans) | set(gaps) == set(definitions())
    return plans, gaps


def writer_cases():
    return {key: PROOF for key in inventory()[0]}


def field_cases():
    return {f"{plan.model.__module__}.{plan.model.__name__}.{plan.field}": PROOF
            for plan in inventory()[0].values()}
