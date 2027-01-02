"""A new custom response/list pipeline must lose its automatic scalar-read reason."""
from dataclasses import replace
from types import SimpleNamespace

import pytest
from rest_framework import generics, serializers

from tests.census.adapters.d10_completion_routes import scalar_read_reason
from tests.census.discovery_census_D10 import ReadRoute

pytestmark = pytest.mark.area_api_contract


class Scalar(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)


class Detail(generics.RetrieveAPIView):
    serializer_class = Scalar


def route(cls=Detail, method="GET"):
    return ReadRoute("synthetic", "synthetic", "/synthetic/<int:pk>",
                     getattr(cls, method.lower()), False, method, cls)


def test_only_the_unchanged_scalar_retrieve_pipeline_gets_a_non_list_reason():
    reason = scalar_read_reason(route())
    assert isinstance(reason, str)
    assert "unchanged DRF retrieve of one object" in reason
    assert "scalar representation" in reason
    assert scalar_read_reason(replace(route(), method="POST")) is None
    assert scalar_read_reason(replace(route(), view_cls=None)) is None


@pytest.mark.parametrize("override", ["get", "retrieve", "get_serializer", "get_serializer_class",
                                     "dispatch", "finalize_response"])
def test_any_custom_retrieve_pipeline_stays_a_named_read_gap(override):
    cls = type("ChangedDetail", (Detail,), {override: lambda self, *args, **kwargs: []})
    assert scalar_read_reason(route(cls)) is None


@pytest.mark.parametrize("kind", ["list_serializer", "custom_representation", "custom_constructor"])
def test_a_collection_or_custom_serializer_cannot_claim_scalar_read_coverage(kind):
    if kind == "list_serializer":
        schema = serializers.ListSerializer
    elif kind == "custom_representation":
        schema = type("Collection", (Scalar,), {"to_representation": lambda self, value: []})
    else:
        schema = type("Constructor", (Scalar,), {"__new__": lambda cls, *args, **kwargs: SimpleNamespace()})
    cls = type("ChangedSchemaDetail", (Detail,), {"serializer_class": schema})
    assert scalar_read_reason(route(cls)) is None
