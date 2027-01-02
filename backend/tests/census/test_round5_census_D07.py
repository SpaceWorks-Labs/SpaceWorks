"""Round 5 pins (decision 619; runtime UNRUN): success schemas, state builders, collaborator rows, source-derived contracts."""
import pytest
from django.http import HttpResponse

from tests.census.inventory_census_D07 import operations

pytestmark = [pytest.mark.area_auth, pytest.mark.area_tenancy]


def test_media_keyed_successes_collapse_to_one_binary_status_and_keep_real_ambiguity():
    from drf_spectacular.types import OpenApiTypes
    from rest_framework import serializers
    from tests.census.success_schema_census_D07 import media_successes

    class A(serializers.Serializer):
        id = serializers.IntegerField()

    binary = {(200, "image/png"): OpenApiTypes.BINARY, (200, "application/pdf"): OpenApiTypes.BINARY, 404: A}
    assert media_successes(binary) == [(200, ("__binary__", "image/png", "application/pdf"))]
    assert media_successes({(200, "image/png"): OpenApiTypes.BINARY}) == [(200, ("__binary__", "image/png"))]
    assert media_successes({200: A}) == [(200, A)]
    assert media_successes({(200, "application/json"): A}) == [(200, A)]
    mixed = media_successes({(200, "application/json"): A, (200, "image/png"): OpenApiTypes.BINARY})
    assert len(mixed) == 2  # still ambiguous: the caller refuses it, nothing is guessed
    assert media_successes({200: A, 201: A}) == [(200, A), (201, A)]


def test_binary_witness_needs_a_declared_media_type_and_a_body():
    from tests.census.success_schema_census_D07 import binary_witness
    assert binary_witness(HttpResponse(b"%PDF", content_type="application/pdf"), ("image/png", "application/pdf"))
    assert not binary_witness(HttpResponse(b"", content_type="image/png"), ("image/png",))
    assert not binary_witness(HttpResponse(b"{}", content_type="application/json"), ())
    assert not binary_witness(HttpResponse(b"x", content_type="image/png"), ("application/pdf",))
    assert binary_witness(HttpResponse(b"x", content_type="image/webp"), ())


def test_raw_object_schemas_and_polymorphic_proxies_yield_their_declared_witness():
    from drf_spectacular.utils import PolymorphicProxySerializer
    from rest_framework import serializers
    from tests.census.success_schema_census_D07 import polymorphic_fields, raw_object_fields

    assert raw_object_fields({"type": "object", "required": ["id", "name"], "properties": {}}) == ("id", "name")
    assert raw_object_fields({"type": "array"}) == () and raw_object_fields(None) == ()

    class One(serializers.Serializer):
        id = serializers.IntegerField(read_only=True)
        status = serializers.CharField(read_only=True)
        extra = serializers.CharField(read_only=True)

    class Two(serializers.Serializer):
        id = serializers.IntegerField(read_only=True)
        status = serializers.CharField(read_only=True)

    proxy = PolymorphicProxySerializer(component_name="R5Outcome", serializers=[One, Two], resource_type_field_name=None)
    assert polymorphic_fields(proxy) == ("id", "status")
    assert polymorphic_fields(One()) == ()


def test_state_builders_name_mounted_card_asset_station_and_issue_routes():
    from tests.census.adapters.d07_state_builders import ISSUE_STAGES, STATION_ROUTES, _uuid_asset_route
    names = {op.bare_name for op in operations()}
    assert set(ISSUE_STAGES) <= names and STATION_ROUTES <= names
    assert any(_uuid_asset_route(op) for op in operations()), "no mounted card-design <uuid:asset_id> route"


def test_collaborator_rows_cover_exactly_the_two_second_tenant_models():
    from tests.census.adapters.d07_collaborator_rows import LABELS
    assert LABELS == {"events.EventCollaborator", "events.EventSeriesCollaborator"}
