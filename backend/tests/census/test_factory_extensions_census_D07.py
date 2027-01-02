"""Factory controls protect full validation, declared bodylessness and real children."""
from types import SimpleNamespace

import pytest
from rest_framework import serializers

from tests.census.adapters.d07_factory import from_objects, prepare
from tests.census.adapters.d07_inputs import instantiate_input, sample, validated
from tests.census.adapters.d07_models import selector_models
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter, World
from tests.census.inventory_census_D07 import operations
from tests.census.test_objects_census_D07 import object_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy]


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_declared_bodyless_and_nested_commands_use_real_local_bindings(object_world, transport):
    from apps.bookings.models import Booking
    from apps.bookings.views_admin_space_detail import BookableSpaceImageDeleteView
    from apps.bookings.views_arrival import BookingArrivalReverseView

    world = from_objects(object_world.home, object_world.actor,
                         object_world.rows[object_world.home.pk], object_world.clients)
    # These only certify construction. HTTP behavior is exercised separately by
    # the object census; no factory control is entered as a role/behavioral proof.
    for op in operations():
        if op.cls not in {BookableSpaceImageDeleteView, BookingArrivalReverseView}:
            continue
        prepared = prepare(op, world, transport=transport)
        assert prepared.body == {}
        assert prepared.input_kind == "no_input"
        assert prepared.client is world.clients[transport]
        assert prepared.bindings["pk"] == world.objects["bookings.BookableSpace"].pk
        if op.cls is BookableSpaceImageDeleteView:
            assert prepared.serializer is None
        else:
            assert selector_models(op.cls.post, "booking_id") == frozenset({Booking})
            assert prepared.bindings["booking_id"] == world.objects["bookings.Booking"].pk
            assert prepared.serializer.validated_data == {}


def test_optional_text_retry_keeps_complete_object_validation():
    from apps.bookings.serializers_staff_tools import BookingDetailsInputSerializer

    options = {"context": {}, "partial": False}
    operation = SimpleNamespace(key="booking-details-control")
    body, validator = validated(BookingDetailsInputSerializer, World(), options, None, operation)
    assert body == {"note": "census"}
    assert validator.validated_data == body
    with pytest.raises(UnsupportedAdapter, match="domain facts needed"):
        validated(BookingDetailsInputSerializer, World(), options, {"note": []}, operation)


def test_custom_field_sample_runs_its_wrapped_serializer_and_normalizer():
    from apps.events.certificate_templates import DEFAULT_CERTIFICATE_TEMPLATE
    from apps.events.serializers_certificate_templates import CertificateTemplateWriteSerializer

    schema = CertificateTemplateWriteSerializer()
    value = sample(schema.fields["parameters"], World(), "parameters")
    assert value == {}
    checked = CertificateTemplateWriteSerializer(data={"parameters": value})
    assert checked.is_valid(), checked.errors
    assert checked.validated_data["parameters"] == DEFAULT_CERTIFICATE_TEMPLATE


def test_instantiated_many_input_keeps_request_context_and_required_fields():
    class Row(serializers.Serializer):
        label = serializers.CharField()
    context = {"request": object()}
    schema = Row(many=True)
    checked = instantiate_input(schema, data=[{"label": "control"}], context=context, partial=False)
    assert checked.context is context
    assert checked.is_valid(), checked.errors
    assert checked.validated_data == [{"label": "control"}]
    invalid = instantiate_input(schema, data=[{}], context=context, partial=False)
    assert invalid.is_valid() is False
    assert invalid.errors[0]["label"][0].code == "required"
