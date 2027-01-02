from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

import pytest
from django.test import override_settings
from django.urls import path
from drf_spectacular.generators import SchemaGenerator
from PIL import Image
from rest_framework.exceptions import ValidationError

from apps.evidence.storage import StorageUnavailable
from apps.maintenance import serializers, services_shared, storage
from apps.maintenance.repairs import serializers_issues, services_work
from apps.maintenance.repairs import storage as repair_storage
from apps.maintenance.views_feed import MaintenanceFeedCalendarView, MaintenanceFeedView


@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.parametrize("document", [False, True])
def test_private_validation_closes_object_stream(monkeypatch, failure, document):
    class ObjectBody(BytesIO):
        def read(self, *args):
            if failure:
                raise OSError("storage read failed")
            return super().read(*args)

    if document:
        payload, mime = b"%PDF-1.7", "application/pdf"
    else:
        with BytesIO() as image:
            Image.new("RGB", (8, 8), "red").save(image, "JPEG")
            payload, mime = image.getvalue(), "image/jpeg"
        assert len(payload) > 64
    body = ObjectBody(payload)
    client = SimpleNamespace(get_object=lambda **kwargs: {"Body": body, "ContentType": mime})
    if document:
        monkeypatch.setattr(storage, "_client", lambda: client)
        monkeypatch.setattr(storage, "object_size", lambda key: len(payload))
        validate, key = storage.validate_log_document_object, "machines/1/2/logs/file.pdf"
    else:
        monkeypatch.setattr(repair_storage, "_client", lambda: client)
        monkeypatch.setattr(repair_storage, "finalize", lambda key: len(payload))
        validate, key = repair_storage.validated_photo, "repairs/1/file.jpg"
    if failure:
        with pytest.raises(StorageUnavailable):
            validate(key)
    else:
        result = validate(key)
        if document:
            result = result.size, result.content_type
        assert result == (len(payload), mime)
    assert body.closed


@pytest.mark.parametrize(("value", "code"), [("NaN", "invalid"), ("1.2551", "max_decimal_places"),
                                            ("10000000000.000", "max_digits")])
def test_repair_amount_revalidates_precision_and_size(value, code):
    with pytest.raises(ValidationError) as caught:
        services_work._amount(value)
    assert caught.value.status_code == 400
    assert caught.value.get_codes() == {"amount": [code]}
    assert services_work._amount("1.255") == Decimal("1.255")


@pytest.mark.parametrize(("clean", "value", "field"), [
    (services_shared.clean_date, "2026-02-30", "next_due"),
    (services_shared.clean_performed_at, "2026-02-30T00:00:00Z", "performed_at"),
    (services_shared.clean_cost, "1.1111", "cost"),
])
def test_maintenance_model_validation_uses_field_errors(clean, value, field):
    with pytest.raises(ValidationError) as caught:
        clean(value)
    assert caught.value.status_code == 400
    assert caught.value.get_codes() == {field: "invalid" if field != "cost" else ["invalid"]}


def test_strict_serializers_return_field_codes_for_unexpected_input():
    for serializer_type in (serializers.StrictFieldsSerializer, serializers.EmptyActionSerializer):
        with pytest.raises(ValidationError) as caught:
            serializer_type(data={"surplus": True}).is_valid(raise_exception=True)
        assert caught.value.status_code == 400
        assert caught.value.get_codes() == {"surplus": "invalid"}


def test_issue_name_fallbacks_and_key_ownership_use_concrete_values():
    name = serializers_issues.IssueEventSerializer().get_actor_name(
        SimpleNamespace(actor=SimpleNamespace(display_name="", first_name="")),
    )
    assert name == "Staff"
    serializer = serializers_issues.IssueReportListSerializer()
    assert serializer.get_reporter_name(SimpleNamespace(pk=1, reporter_name="  Alex Smith  ")) == "Alex"
    assert serializer.get_reporter_name(SimpleNamespace(pk=2, reporter_name="   ")) == ""
    assert repair_storage.owns_key("repairs/1/", 1) is False
    assert repair_storage.owns_key("repairs/1/file.jpg", 1) is True


def test_maintenance_calendar_operations_have_summaries():
    patterns = (
        path("makerspaces/<int:makerspace_id>/maintenance/feed", MaintenanceFeedView.as_view()),
        path("makerspaces/<int:makerspace_id>/maintenance/feed/<str:raw_token>.ics",
             MaintenanceFeedCalendarView.as_view()),
    )
    with override_settings(ROOT_URLCONF=patterns):
        paths = SchemaGenerator(patterns=patterns).get_schema(request=None, public=True)["paths"]
    base = paths["/makerspaces/{makerspace_id}/maintenance/feed"]
    assert base["get"]["summary"] == "Get the maintenance calendar feed status"
    assert base["post"]["summary"] == "Create or rotate the maintenance calendar feed link"
    assert base["delete"]["summary"] == "Revoke the maintenance calendar feed link"
    download = paths["/makerspaces/{makerspace_id}/maintenance/feed/{raw_token}.ics"]["get"]
    assert download["summary"] == "Download the maintenance calendar"
    assert "text/calendar" in download["responses"]["200"]["content"]
