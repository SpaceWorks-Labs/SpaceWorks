from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from django.core.exceptions import ValidationError
from django.test import RequestFactory, override_settings
from django.urls import path
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework import serializers

from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.inventory import equipment_plan_service
from apps.inventory.equipment_kit_views import (
    KitArchiveView, KitPublicationView, KitTemplateDetailView, KitTemplateListView, KitVersionCreateView,
)
from apps.inventory.equipment_picker import _due_back
from apps.inventory.equipment_proposal_receipts import receipt_matches
from apps.inventory.equipment_public_kit_views import PublicKitDetailView, PublicKitListView
from apps.inventory.kit_serializers import KitDefinitionField
from apps.inventory.middleware_hmac import FrontendHMACMiddleware
from apps.inventory.middleware_observability import BAD_SIGNATURE, failure_reason


urlpatterns = []


class ProductPatch(serializers.Serializer):
    kit_components = KitDefinitionField(required=False)


def test_supplied_kit_component_in_patch_gets_a_key():
    data = ProductPatch(data={"kit_components": [{"label": "Probe", "quantity": 1}]}, partial=True)

    assert data.is_valid(), data.errors
    component, = data.validated_data["kit_components"]
    assert str(UUID(component["key"])) == component["key"]
    assert component["quantity"] == 1


def test_supplied_kit_component_in_patch_still_needs_quantity():
    data = ProductPatch(data={"kit_components": [{"label": "Probe"}]}, partial=True)

    assert not data.is_valid()
    assert data.errors["kit_components"][0]["quantity"][0].code == "required"


def test_non_ascii_receipt_digest_is_refused():
    receipt = SimpleNamespace(
        imported_nonreplayable=False, intent_version=2, fingerprint_version=2, payload_sha256="é" * 64,
    )
    assert receipt_matches(receipt, "a" * 64) is False
    receipt.payload_sha256 = "a" * 64
    assert receipt_matches(receipt, "a" * 64) is True


def test_large_stored_kit_is_refused_before_locking_products(monkeypatch):
    version = SimpleNamespace(lines=[{"product_id": index} for index in range(1, 52)])
    select_products = Mock()
    monkeypatch.setattr(equipment_plan_service, "connection", SimpleNamespace(in_atomic_block=True))
    monkeypatch.setattr(equipment_plan_service, "require_feature", Mock())
    monkeypatch.setattr(equipment_plan_service.EquipmentKitTemplate.objects, "select_for_update",
                        Mock(**{"return_value.filter.return_value.first.return_value": object()}))
    monkeypatch.setattr(equipment_plan_service.EquipmentKitVersion.objects, "select_for_update",
                        Mock(**{"return_value.filter.return_value.first.return_value": version}))
    monkeypatch.setattr(equipment_plan_service.InventoryProduct.objects, "select_for_update", select_products)

    with pytest.raises(ValidationError, match="Kit is unavailable"):
        equipment_plan_service.create_plan_locked(
            makerspace=object(), borrower=object(), actor=object(), kit_id=1, version_number=1,
        )

    select_products.assert_not_called()


@pytest.mark.django_db
def test_equipment_due_back_ignores_lines_returned_from_partially_returned_loans():
    from tests.test_request_workflow import make_product, make_space, make_user

    maker = make_space("line-audit-due-back")
    borrower = make_user("line-audit-due-borrower")
    product = make_product(maker, name="Probe")
    other_product = make_product(maker, name="Cable")
    due = timezone.now()
    request = HardwareRequest.objects.create(
        makerspace=maker, requester=borrower, requester_username=borrower.username,
        status=HardwareRequest.Status.PARTIALLY_RETURNED, return_due_at=due,
    )
    HardwareRequestItem.objects.create(
        request=request, product=product, requested_quantity=1, accepted_quantity=1,
        issued_quantity=1, returned_quantity=1,
    )
    HardwareRequestItem.objects.create(
        request=request, product=other_product, requested_quantity=1, accepted_quantity=1,
        issued_quantity=1,
    )

    assert _due_back([product, other_product], maker.pk) == {other_product.pk: due}


@pytest.mark.django_db
def test_confirmed_contact_limits_count_only_that_contacts_open_loans(monkeypatch):
    from apps.inventory import availability_loan_limits as limits
    from apps.makerspaces.anonymous_requesters import get_or_create_anonymous_requester
    from tests.test_request_workflow import make_product, make_space

    space = make_space("line-audit-contact-limit")
    principal = get_or_create_anonymous_requester(space)
    product = make_product(space)
    for key in ("first-contact", "other-contact"):
        request = HardwareRequest.objects.create(
            makerspace=space, requester=principal, requester_username="",
            status=HardwareRequest.Status.ISSUED,
            anonymous_idempotency_key_fingerprint=f"marker-{key}", anonymous_payload_fingerprint=key,
        )
        HardwareRequestItem.objects.create(
            request=request, product=product, requested_quantity=1, accepted_quantity=1, issued_quantity=1,
        )
    monkeypatch.setattr(limits, "feature_enabled", Mock(return_value=True))
    monkeypatch.setattr(limits, "_borrower_caps", Mock(side_effect=[(1, None), (None, 1), (1, 1)]))

    for code in ("loan_limit", "item_limit"):
        with pytest.raises(limits.ValidationError) as exc:
            limits.enforce_borrow_limits(space, principal, 1, contact_key="first-contact")
        assert exc.value.status_code == 400
        assert exc.value.detail["code"] == code
    assert limits.enforce_borrow_limits(space, principal, 1, contact_key="new-contact") is None


@override_settings(HMAC_PROTECTED_PATH_PREFIXES=["/api/v1/public/"], API_CLIENT_AUTH_REQUIRED=True)
def test_hmac_prefix_uses_application_path_with_script_name():
    request = RequestFactory().get("/api/v1/public/makerspaces", SCRIPT_NAME="/spaceworks")
    middleware = FrontendHMACMiddleware(Mock())

    assert request.path == "/spaceworks/api/v1/public/makerspaces"
    assert middleware._is_protected_path(request) is True


@override_settings(HMAC_PROTECTED_PATH_PREFIXES=["/api/v1/public/"], API_CLIENT_AUTH_REQUIRED=True)
def test_hmac_non_ascii_signature_has_normal_unauthorized_response():
    request = RequestFactory().get(
        "/api/v1/public/makerspaces",
        headers={"X-Client-Id": "example", "X-Timestamp": "1", "X-Signature": "é"},
    )
    downstream = Mock()

    response = FrontendHMACMiddleware(downstream)(request)

    assert response.status_code == 401
    assert failure_reason(request) == BAD_SIGNATURE
    downstream.assert_not_called()


@override_settings(ROOT_URLCONF=__name__)
def test_equipment_kit_operation_summaries_are_in_openapi():
    staff = "admin/makerspace/<int:makerspace_id>/equipment-kits"
    public = "public/m/<slug:makerspace_slug>/equipment-kits"
    detail = "/<int:kit_id>"
    operations = [
        (staff, KitTemplateListView), (staff + detail, KitTemplateDetailView),
        (staff + detail + "/versions", KitVersionCreateView),
        (staff + detail + "/publication", KitPublicationView),
        (staff + detail + "/archive", KitArchiveView),
        (public, PublicKitListView), (public + detail, PublicKitDetailView),
    ]
    schema = SchemaGenerator(patterns=[
        path(f"api/v1/{route}", view.as_view()) for route, view in operations
    ]).get_schema(public=True)
    assert sorted(operation["summary"] for methods in schema["paths"].values() for operation in methods.values()) == [
        "Add an equipment kit version", "Create an equipment kit", "Get a published equipment kit",
        "Get an equipment kit", "List equipment kits", "List published equipment kits",
        "Set equipment kit archive status", "Set equipment kit publication",
    ]
