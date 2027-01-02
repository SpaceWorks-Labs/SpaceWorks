from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from botocore.exceptions import ClientError
from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import override_settings
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.evidence import abandoned_upload_candidates as candidates
from apps.evidence import admin, finalization, image_validation, reports, storage, views
from apps.evidence.models import EvidenceObjectRetentionState, EvidencePhoto
from apps.evidence.urls import urlpatterns as evidence_patterns
from apps.inventory import views_consumable_sources, views_watch
from apps.makerspaces import limits
from apps.procurement import reports as procurement_reports
from apps.procurement import services_refill, signals as procurement_signals
from apps.procurement import storage as procurement_storage
from apps.procurement import views_items_export, views_receipts
from apps.warranty import models as warranty_models
from apps.warranty import signals as warranty_signals
from apps.warranty import storage as warranty_storage
from apps.warranty import views_documents

urlpatterns = []


def _request(verb, body=None):
    factory = APIRequestFactory()
    request = getattr(factory, verb)("/", data={} if body is None else body, format="json")
    force_authenticate(request, user=object())
    return request


def test_live_evidence_report_groups_by_rollup_timezone_and_counts_expiry(monkeypatch):
    created = datetime(2025, 1, 1, 4, tzinfo=UTC)
    photos = Mock(**{"values_list.return_value.iterator.return_value": [
        (created, "issue", 10, EvidenceObjectRetentionState.Status.EXPIRED),
        (created, "issue", 20, None),
    ]})
    monkeypatch.setattr(EvidencePhoto.objects, "filter", Mock(return_value=photos))
    monkeypatch.setattr(reports, "_attached_ids", Mock(return_value={}))

    with timezone.override(ZoneInfo("America/New_York")):
        buckets = reports._live_buckets(1, None, None)

    [(bucket, metrics)] = buckets.items()
    assert (bucket[0].isoformat(), bucket[1]) == ("2024-12-31", "issue")
    assert (metrics["created_count"], metrics["object_live_count"], metrics["object_expired_count"]) == (2, 1, 1)
    assert metrics["bytes"] == 30


@override_settings(EVIDENCE_ABANDONED_UPLOAD_RETENTION_DAYS=30, EVIDENCE_URL_TTL_SECONDS=86400)
def test_abandoned_retention_checks_invalid_override_and_honors_presign_lifetime(monkeypatch):
    row = {"abandoned_upload_retention_days": 0, "abandoned_upload_cleanup_enabled": True}
    queryset = Mock(**{"values.return_value.first.return_value": row})
    monkeypatch.setattr(candidates.EvidenceRetentionPolicy.objects, "filter", Mock(return_value=queryset))

    assert candidates.abandoned_policy(1) == (True, 30, 0, 0)
    with pytest.raises(candidates.InvalidAbandonedPolicy, match="out of range"):
        candidates.minimum_age(0)
    assert candidates.minimum_age(1) == timedelta(days=1, seconds=1)


def test_evidence_admin_does_not_sign_missing_preview(monkeypatch):
    monkeypatch.setattr(admin, "object_exists", Mock(return_value=False))
    sign = Mock()
    monkeypatch.setattr(admin, "presigned_get_url", sign)
    photo = SimpleNamespace(object_key="evidence/1/issue/photo")

    assert admin.EvidencePhotoAdmin.photo_preview(SimpleNamespace(_expired_label=lambda obj: None), photo) == "(image unavailable)"
    sign.assert_not_called()


def test_evidence_finalization_returns_missing_on_concurrent_cleanup(monkeypatch):
    from apps.makerspaces.models_storage_reservations import StorageQuotaReservation

    monkeypatch.setattr(StorageQuotaReservation.objects, "filter", Mock(**{"return_value.first.return_value": None}))
    monkeypatch.setattr(finalization, "_claim", Mock(side_effect=EvidencePhoto.DoesNotExist))
    drop = Mock()
    monkeypatch.setattr(storage, "delete_object", drop)

    assert finalization.finalize_upload(SimpleNamespace(pk=2, object_key="evidence/1/issue/photo"), 512) is None
    drop.assert_not_called()


def test_attachment_refuses_a_missing_photo_before_touching_sidecar(monkeypatch):
    photos = Mock(**{"filter.return_value.first.return_value": None})
    monkeypatch.setattr(EvidencePhoto.objects, "select_for_update", Mock(return_value=photos))
    sidecar = Mock()
    monkeypatch.setattr(finalization.EvidenceUploadFinalization.objects, "select_for_update", sidecar)

    assert finalization.lock_evidence_for_attachment(2) is False
    sidecar.assert_not_called()


def test_evidence_mime_parser_treats_image_syntax_failure_as_invalid(monkeypatch):
    image = Mock(width=1, height=1, format="PNG", **{"verify.side_effect": SyntaxError("image parse failure")})
    monkeypatch.setattr(image_validation.Image, "open", Mock(return_value=nullcontext(image)))

    assert image_validation.image_mime_from_bytes(b"invalid image") is None


def test_missing_evidence_bucket_returns_503_and_storage_code(monkeypatch):
    failure = ClientError({"ResponseMetadata": {"HTTPStatusCode": 404}, "Error": {"Code": "NoSuchBucket"}}, "HeadObject")
    monkeypatch.setattr(storage, "_client", Mock(return_value=Mock(**{"head_object.side_effect": failure})))
    monkeypatch.setattr(views, "require_module", Mock())
    monkeypatch.setattr(views.EvidenceDetailView, "get_object", Mock(return_value=SimpleNamespace(
        pk=2, makerspace_id=1, makerspace=object(), object_key="evidence/1/issue/photo",
    )))
    monkeypatch.setattr(EvidenceObjectRetentionState.objects, "filter", Mock(**{"return_value.first.return_value": None}))
    sign = Mock()
    monkeypatch.setattr(views, "presigned_get_url", sign)

    response = views.EvidenceDetailView.as_view(permission_classes=[])(_request("get"), pk=2)

    assert response.status_code == 503
    assert response.data["code"] == "storage_unavailable"
    sign.assert_not_called()


def test_private_evidence_and_document_urls_are_never_cached(monkeypatch):
    target = SimpleNamespace(pk=2, makerspace=object(), makerspace_id=1, object_key="evidence/1/issue/photo")
    monkeypatch.setattr(views, "require_module", Mock())
    monkeypatch.setattr(views.EvidenceDetailView, "get_object", Mock(return_value=target))
    monkeypatch.setattr(EvidenceObjectRetentionState.objects, "filter", Mock(**{"return_value.first.return_value": None}))
    monkeypatch.setattr(views, "object_exists", Mock(return_value=True))
    monkeypatch.setattr(views.audit, "record", Mock())
    # The view records who looked under the space lock; neither needs a database here.
    monkeypatch.setattr(views, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(views, "lock_makerspaces", create_autospec(views.lock_makerspaces))
    monkeypatch.setattr(views_receipts, "resolve_receipt", Mock(return_value=SimpleNamespace(pk=3, object_key="receipt.pdf")))
    monkeypatch.setattr(views_documents, "resolve_document", Mock(return_value=SimpleNamespace(
        pk=4, warranty=object(), object_key="warranty.pdf", original_filename="Receipt.pdf",
    )))
    monkeypatch.setattr(views_documents, "enforce", Mock())
    url = "https://storage.example.test/document"
    monkeypatch.setattr(views, "presigned_get_url", Mock(return_value=url))
    monkeypatch.setattr(procurement_storage, "presigned_get_url", Mock(return_value=url))
    monkeypatch.setattr(warranty_storage, "presigned_get_url", Mock(return_value=url))

    for view in (views.EvidenceDetailView, views_receipts.ToBuyReceiptUrlView, views_documents.WarrantyDocumentUrlView):
        response = view.as_view(permission_classes=[])(_request("get"), pk=2)
        assert response.status_code == 200
        assert response.data["url"] == url
        assert response["Cache-Control"] == "private, no-store"


@override_settings(ROOT_URLCONF=__name__)
def test_evidence_watch_and_consumable_source_have_operation_summaries():
    from django.urls import path

    schema = SchemaGenerator(patterns=[*evidence_patterns,
        path("m/<slug:makerspace_slug>/items/<int:pk>/watch", views_watch.PublicInventoryWatchView.as_view()),
        path("makerspaces/<int:makerspace_id>/sources/<int:pk>", views_consumable_sources.ConsumableSourceListView.as_view()),
    ]).get_schema(public=True)
    summaries = {op["summary"] for methods in schema["paths"].values() for op in methods.values()}
    assert {"Create an evidence upload URL", "Get an evidence photo URL", "Get your stock watch",
            "Subscribe to a stock watch", "Unsubscribe from a stock watch", "List sources for a consumable"} <= summaries


def test_zero_elapsed_procurement_time_keeps_zero_in_report():
    assert procurement_reports._hours(timedelta()) == 0
    assert procurement_reports._hours(None) is None


def test_procurement_refill_refuses_unrepresentable_credit():
    from django.db.models import DecimalField

    field = DecimalField(max_digits=5, decimal_places=2)
    row = SimpleNamespace(remaining=Decimal("999.98"), _meta=SimpleNamespace(get_field=lambda name: field))
    assert services_refill._validated_remaining(row, Decimal("0.01")) == Decimal("999.99")
    for amount in (Decimal("0.001"), Decimal("0.02")):
        with pytest.raises(ValidationError) as exc:
            services_refill._validated_remaining(row, amount)
        assert exc.value.status_code == 400
        assert exc.value.detail["amount"].code == "invalid"


def test_procurement_export_propagates_local_action_refusal_before_scope(monkeypatch):
    gate = Mock(side_effect=PermissionDenied)
    scope = Mock()
    monkeypatch.setattr(views_items_export, "gate_local_any_action", gate)
    monkeypatch.setattr(views_items_export.access, "scope_items", scope)

    response = views_items_export.ToBuyExportView.as_view(permission_classes=[])(_request("get"), makerspace_id=1)

    assert response.status_code == 403
    assert response.data["detail"].code == "permission_denied"
    assert gate.call_args.kwargs["before"] is views_items_export.require_tobuy
    scope.assert_not_called()


def test_receipt_rejects_foreign_key_before_duplicate_lookup(monkeypatch):
    monkeypatch.setattr(views_receipts, "resolve_item", Mock(return_value=SimpleNamespace(makerspace_id=1)))
    monkeypatch.setattr(views_receipts, "assert_can_manage", Mock())
    existing = Mock()
    monkeypatch.setattr(views_receipts.ToBuyReceipt.objects, "filter", existing)
    body = {"object_key": "procurement/2/a.pdf"}

    response = views_receipts.ToBuyReceiptListCreateView.as_view(permission_classes=[])(_request("post", body), pk=2)

    assert response.status_code == 400
    assert response.data["object_key"].code == "invalid"
    existing.assert_not_called()


def test_procurement_and_warranty_validate_body_and_close_stream(monkeypatch):
    for module, key, validate in (
        (procurement_storage, "procurement/1/a.pdf", procurement_storage.validate_receipt_object),
        (warranty_storage, "warranty/1/a.pdf", warranty_storage.validate_warranty_object),
    ):
        body = BytesIO(b"%PDF-1.5 receipt")
        response = {"Body": body, "ContentType": "image/png"}
        monkeypatch.setattr(module, "object_size", Mock(return_value=len(body.getvalue())))
        monkeypatch.setattr(module, "_client", Mock(return_value=Mock(**{"get_object.return_value": response})))

        with pytest.raises(ValidationError) as exc:
            validate(key)
        assert exc.value.status_code == 400
        assert exc.value.detail["object_key"].code == "invalid_document"
        assert body.closed


def test_unconfirmed_receipt_or_warranty_object_delete_does_not_credit_quota(monkeypatch):
    from apps.tenant_migration import gate_runtime

    monkeypatch.setattr(gate_runtime, "tenant_write", Mock(return_value=nullcontext()))
    space = type("Space", (), {"pk": 1, "objects": Mock(**{"filter.return_value.exists.return_value": True})})()
    deferred = Mock()
    freed = Mock()
    monkeypatch.setattr(limits, "free_storage", freed)
    monkeypatch.setattr(procurement_signals.transaction, "on_commit", deferred)
    for namespace, delete, parent, storage_module, audit_action in (
        (procurement_signals, procurement_signals.delete_to_buy_receipt_object, "to_buy_item",
         procurement_storage, "procurement.receipt_delete_failed"),
        (warranty_signals, warranty_signals.delete_warranty_document_object, "warranty",
         warranty_storage, "warranty.document_delete_failed"),
    ):
        receipt = SimpleNamespace(pk=3, object_key="example.pdf", size_bytes=4, **{parent: SimpleNamespace(makerspace=space)})
        monkeypatch.setattr(namespace, "archived_authority", Mock(return_value=None))
        audit = Mock()
        monkeypatch.setattr(namespace, "record", audit)
        monkeypatch.setattr(namespace, "lock_makerspaces", create_autospec(namespace.lock_makerspaces))  # the failure record takes the space lock
        monkeypatch.setattr(storage_module, "delete_object", Mock(return_value=False))

        delete(None, receipt, "default")
        assert deferred.call_args.kwargs == {"using": "default", "robust": True}
        deferred.call_args.args[0]()
        freed.assert_not_called()
        assert audit.call_args.args == (None, audit_action)


def test_warranty_rejects_a_vendor_from_another_tenant():
    from apps.procurement.models import Vendor

    warranty = warranty_models.Warranty(makerspace_id=1, vendor=Vendor(pk=2, makerspace_id=3))

    with pytest.raises(DjangoValidationError) as exc:
        warranty.clean()
    assert exc.value.message_dict == {"vendor": ["Choose a vendor of this makerspace."]}


@pytest.mark.django_db
def test_warranty_document_url_conceals_an_inconsistent_host_tenant(monkeypatch):
    from apps.inventory.models import InventoryAsset
    from apps.warranty import access
    from tests.test_request_workflow import make_product, make_space

    owner = make_space("line-audit-warranty-owner")
    other = make_space("line-audit-warranty-other")
    asset = InventoryAsset.objects.create(makerspace=other, product=make_product(other), asset_tag="Line-1")
    warranty = warranty_models.Warranty.objects.create(makerspace=owner, asset=asset)
    document = warranty_models.WarrantyDocument.objects.create(
        warranty=warranty, object_key=f"warranty/{owner.pk}/receipt.pdf", original_filename="Receipt.pdf",
        content_type="application/pdf", size_bytes=12,
    )
    monkeypatch.setattr(access.rbac, "scope_by_visibility_or_action", lambda user, action, qs, **kw: qs)
    sign = Mock()
    monkeypatch.setattr(warranty_storage, "presigned_get_url", sign)
    view = views_documents.WarrantyDocumentUrlView.as_view(permission_classes=[])

    response = view(_request("get"), pk=document.pk)
    unknown = view(_request("get"), pk=document.pk + 1)

    assert (response.status_code, unknown.status_code) == (404, 404)
    assert response.data == unknown.data
    assert response.data["detail"].code == "not_found"
    sign.assert_not_called()
