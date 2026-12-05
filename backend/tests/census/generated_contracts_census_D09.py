"""Add hostile-input/read contracts to the existing read-only source compiler.

D11 source/persistence helpers are reused, never edited or credited to D09.
Every D09 mount needs its full corpus in both clients before HTTP coverage joins.
"""
from dataclasses import dataclass
from functools import lru_cache
import inspect

from drf_spectacular.utils import OpenApiResponse
from rest_framework import generics, mixins, serializers as s

from tests.census.adapters.d09_schema import schema_view
from tests.census.corpus_census_D09 import invalid_contract
from tests.census.generated_collections_census_D09 import supported
from tests.census.generated_persistence_census_D09 import compile_plan as persistence_plan
from tests.census.generated_reviews_census_D09 import root_decoder
from tests.census.generated_source_census_D11 import SourceGap
from tests.census.input_inventory_census_D09 import operations, schema_variants

SCALARS = {s.CharField, s.SlugField, s.EmailField, s.URLField, s.IntegerField,
           s.FloatField, s.DecimalField, s.BooleanField, s.ChoiceField,
           s.UUIDField, s.DateField, s.DateTimeField, s.TimeField, s.DurationField}


@dataclass(frozen=True)
class HostilePlan:
    persistence: object
    reader: object
    output: object


def fields(schema):
    root = schema()
    root_decoder(schema)  # DRF's own decoder or the reviewed strict one; any other raises its SourceGap
    for name, field in root.fields.items():
        if field.read_only:
            continue
        supported(field, f"{schema.__module__}.{schema.__name__}.{name}", SCALARS)
        if field.source != name or field.write_only:
            raise SourceGap(f"{schema.__name__}.{name}: persisted/read field projection required")
        invalid_contract(field)
    return root


@lru_cache(maxsize=None)
def readers(model):
    found = []
    seen = set()
    for op in operations():
        cls = getattr(op.callback, "cls", None)
        if cls is None or (op.path, op.name) in seen:
            continue
        schema = getattr(cls, "serializer_class", None)
        if (getattr(getattr(schema, "Meta", None), "model", None) is not model
                or getattr(cls, "retrieve", None) is not mixins.RetrieveModelMixin.retrieve
                or inspect.unwrap(getattr(cls, "get", None)) not in {
                    generics.RetrieveAPIView.get, generics.RetrieveUpdateAPIView.get,
                    generics.RetrieveDestroyAPIView.get, generics.RetrieveUpdateDestroyAPIView.get}
                or cls.lookup_field != "pk" or cls.lookup_url_kwarg not in {None, "pk"}):
            continue
        found.append(op)
        seen.add((op.path, op.name))
    return tuple(found)


def compile_plan(operation):
    plan = persistence_plan(operation)
    if plan.family == "service":
        return plan  # reviewed service effect; proven by generated_service_http_census_D09
    if plan.family == "model_destroy":
        raise SourceGap(f"{operation.key}: no field body; asserted disposition belongs to decision 581")
    root = fields(plan.schema)
    choices = readers(plan.model)
    if not choices:
        raise SourceGap(f"{operation.key}: {plan.model._meta.label} has no standard pk detail GET for persisted corpus")
    _view, inspector = schema_view(operation)
    responses = inspector.get_response_serializers()
    declared = responses.get(plan.status, responses.get(str(plan.status))) if isinstance(responses, dict) else None
    output = schema_variants(declared.response if isinstance(declared, OpenApiResponse) else declared)
    kinds = {item if isinstance(item, type) else type(item) for item in output}
    if len(kinds) != 1:
        raise SourceGap(f"{operation.key}: one concrete {plan.status} response serializer needed for JSON projection")
    output = kinds.pop()
    if not issubclass(output, s.Serializer):
        raise SourceGap(f"{operation.key}: list/custom output needs a persisted-field rendering projection")
    writable = {name for name, field in root.fields.items() if not field.read_only}
    shown = {field.source for field in output().fields.values() if not field.write_only}
    if writable - shown:
        raise SourceGap(f"{operation.key}: persisted rendering missing input fields {sorted(writable - shown)}")
    # A reader whose output differs needs a separate, explicit field projection.
    eligible = [op for op in choices if op.callback.cls.serializer_class is output]
    if not eligible:
        raise SourceGap(f"{operation.key}: detail GET/output serializer disagreement needs a projection")
    return HostilePlan(plan, eligible[0], output)
