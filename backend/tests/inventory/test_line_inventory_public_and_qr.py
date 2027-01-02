from unittest.mock import create_autospec
from contextlib import nullcontext
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError
from django.db import IntegrityError
from django.http import Http404
from django.test import override_settings
from PIL import Image
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.boxes import admin as box_admin
from apps.boxes import api_views_eligibility, external_qr, services_scans
from apps.boxes.models import QrCode
from apps.boxes.qr_lookup import by_scanned_key
from apps.boxes.serializers import qr_target_payload
from apps.boxes.serializers_external import ExternalQrAssignSerializer
from apps.evidence.storage import StorageUnavailable
from apps.inventory import notifications_p2, notify_me, public_expected_back
from apps.inventory import public_image_cloud, public_image_promotion, public_image_sniff, public_image_storage
from apps.inventory import public_stats_cache, public_stats_hardware
from apps.inventory.models import TrackingMode
from apps.inventory.views_consumables import ConsumableUseView
from apps.inventory.views_watch import PublicInventoryWatchView
from apps.makerspaces import limits
from apps.procurement import auto_drafts


def _product(**changes):
    return SimpleNamespace(**{
        "is_public": True, "is_archived": False, "is_consumable": False,
        "event_only": False, "public_self_checkout_enabled": True, "available_quantity": 1,
        "public_availability_mode": "exact_count", "tracking_mode": TrackingMode.QUANTITY,
        **changes,
    })


def test_event_only_product_does_not_reveal_expected_back_or_watch_availability():
    product = _product(event_only=True, available_quantity=0, public_show_expected_back=True)
    assert public_expected_back.expected_back_on(product, {}) is None
    assert notifications_p2.public_availability(product) is False
    assert notifications_p2.public_availability(_product(is_consumable=True)) is False


def test_expected_back_uses_annotated_catalogue_date_without_an_item_query(monkeypatch):
    from datetime import UTC, datetime

    from apps.makerspaces import local_time

    due = datetime(2025, 6, 1, tzinfo=UTC)
    query = Mock()
    conversion = Mock(return_value=due)
    monkeypatch.setattr(public_expected_back, "_due_items", query)
    monkeypatch.setattr(local_time, "to_local", conversion)
    product = _product(public_show_expected_back=True, available_quantity=0,
                       _expected_back_due=due, makerspace=object())

    assert public_expected_back.expected_back_on(product, {}) == due.date()
    query.assert_not_called()
    conversion.assert_called_once_with(product.makerspace, due)


def test_stock_watch_conceals_product_refused_by_the_catalogue_audience(monkeypatch):
    from apps.groupings import eligibility
    from apps.inventory import views_watch

    space = SimpleNamespace(public_inventory_enabled=True)
    monkeypatch.setattr(views_watch, "get_public_makerspace", Mock(return_value=space))
    monkeypatch.setattr(views_watch, "require_module_for_servable", Mock())
    monkeypatch.setattr(views_watch.rbac, "scope_public_catalogue", Mock())
    monkeypatch.setattr(views_watch, "get_or_bare_404", Mock(return_value=SimpleNamespace(pk=2)))
    monkeypatch.setattr(eligibility, "require", Mock())
    monkeypatch.setattr(eligibility, "check", Mock(return_value=eligibility.Decision(False, "group_required")))
    subscribe = Mock()
    monkeypatch.setattr(views_watch, "subscribe", subscribe)
    request = APIRequestFactory().post("/watch", {}, format="json")
    force_authenticate(request, user=object())

    response = PublicInventoryWatchView.as_view(permission_classes=[], throttle_classes=[])(request, makerspace_slug="space", pk=2)

    assert response.status_code == 404
    assert response.data["detail"].code == "not_found"
    subscribe.assert_not_called()


def test_public_stats_cache_key_changes_when_name_only_product_is_unpublished(monkeypatch):
    from apps.makerspaces import editions, public_stats_catalogue, public_stats_settings

    monkeypatch.setattr(editions, "current_edition", Mock(return_value=SimpleNamespace(key="full")))
    monkeypatch.setattr(public_stats_catalogue, "source_available", Mock(return_value=True))
    monkeypatch.setattr(public_stats_settings, "read_config", Mock(return_value={"sections": ["lending"]}))
    listing = Mock(**{"order_by.return_value.values_list.return_value.iterator.side_effect": [
        iter([(1, "hidden", False, False)]), iter([]),
    ]})
    monkeypatch.setattr(public_stats_hardware, "_public_products", Mock(return_value=listing))
    space = SimpleNamespace(pk=1, enabled_modules=[], enabled_features=[])

    assert public_stats_cache._key(space) != public_stats_cache._key(space)


@pytest.mark.django_db
def test_public_category_count_matches_the_catalogue_audience(monkeypatch):
    from apps.groupings import eligibility
    from apps.inventory import views
    from apps.inventory.models import Category
    from tests.test_request_workflow import make_product, make_space

    space = make_space("line-audit-category")
    category = Category.objects.create(makerspace=space, name="Test category", slug="test-category")
    visible = make_product(space, name="Visible item", category=category)
    denied = make_product(space, name="Group only item", category=category)
    make_product(space, name="Consumable stock", category=category, is_consumable=True)
    make_product(space, name="Retired item", category=category, is_archived=True)
    monkeypatch.setattr(views, "get_public_makerspace", Mock(return_value=space))
    monkeypatch.setattr(views, "require_public_catalogue", Mock())
    monkeypatch.setattr(eligibility, "require", Mock())
    monkeypatch.setattr(eligibility, "denied_item_ids", Mock(return_value=[denied.pk]))
    monkeypatch.setattr(public_expected_back, "feature_enabled", Mock(return_value=True))
    request = SimpleNamespace(user=object(), query_params={"category": category.slug})
    kwargs = {"makerspace_slug": space.slug}

    [listed] = list(views.PublicInventoryListView(request=request, kwargs=kwargs).get_queryset())
    assert listed == visible
    assert listed._expected_back_due is None
    cats = views.PublicCategoryListView(request=request, kwargs=kwargs).get_queryset().filter(pk=category.pk)
    assert list(cats.values_list("product_count", flat=True)) == [1]


def test_stock_watch_refuses_product_archived_between_lookup_and_lock(monkeypatch):
    space = SimpleNamespace(public_inventory_enabled=True)
    monkeypatch.setattr(notify_me, "require_active_member", Mock())
    monkeypatch.setattr(notify_me, "feature_enabled", Mock(return_value=True))
    monkeypatch.setattr(notify_me, "lock_makerspaces", create_autospec(notify_me.lock_makerspaces))
    missing = type("MissingProduct", (Exception,), {})
    queryset = SimpleNamespace(get=Mock(side_effect=missing), model=SimpleNamespace(
        DoesNotExist=missing, _meta=SimpleNamespace(object_name="InventoryProduct"),
    ))
    product = type("Product", (SimpleNamespace,), {"objects": Mock()})(pk=2, makerspace_id=1, makerspace=space)
    monkeypatch.setattr(notify_me.rbac, "scope_public_catalogue", Mock(return_value=queryset))

    with pytest.raises(Http404) as exc:
        notify_me.subscribe.__wrapped__(product, object())
    assert exc.value.args == ()


@override_settings(PUBLIC_IMAGE_MAX_BYTES=16)
def test_cloud_image_empty_uses_validation_result_instead_of_storage_outage(monkeypatch):
    client = Mock(**{"head_object.return_value": {"ContentLength": 0}})
    storage = SimpleNamespace(_client=lambda: client, FinalizeResult=public_image_storage.FinalizeResult)
    monkeypatch.setattr(public_image_promotion, "_snapshot", Mock(return_value=(
        public_image_storage.FinalizeResult("missing", None), None, None,
    )))
    discard = Mock()
    promote = Mock()
    monkeypatch.setattr(public_image_promotion, "_discard_staging", discard)
    monkeypatch.setattr(public_image_cloud, "promote", promote)

    assert public_image_cloud.finalize(storage, "items/1/photo.png") == storage.FinalizeResult("empty", 0)
    discard.assert_called_once()
    promote.assert_not_called()


def test_public_image_sniff_closes_body_and_checks_declared_type(monkeypatch):
    picture = BytesIO()
    Image.new("RGB", (1, 1)).save(picture, "PNG")
    body = BytesIO(picture.getvalue())
    client = Mock(**{"get_object.return_value": {"Body": body, "ContentType": "image/jpeg"}})
    monkeypatch.setattr(public_image_sniff, "_client", lambda: client)

    assert public_image_sniff.sniff_is_valid_image("items/1/photo.jpg") is False
    assert body.closed


def test_public_image_missing_bucket_is_a_storage_failure(monkeypatch):
    error = ClientError({"ResponseMetadata": {"HTTPStatusCode": 404}, "Error": {"Code": "NoSuchBucket"}}, "HeadObject")
    client = Mock(**{"head_object.side_effect": error})
    monkeypatch.setattr(public_image_storage, "_client", lambda: client)

    with pytest.raises(StorageUnavailable):
        public_image_storage.object_size("items/1/photo.jpg")


def test_public_image_release_needs_explicit_confirmation(monkeypatch):
    free = Mock()
    monkeypatch.setattr(limits, "free_storage", free)
    storage = SimpleNamespace(object_size=lambda key: 100, delete_object=lambda key: 1)
    public_image_storage.release_public_image(object(), "items/1/photo.jpg", storage)
    free.assert_not_called()


def test_legacy_promotion_classifies_object_client_failure():
    storage = SimpleNamespace(_client=Mock(side_effect=OSError("storage unavailable")))
    with pytest.raises(StorageUnavailable):
        public_image_promotion.finalize(storage, "items/1/photo.jpg")


def test_consumable_use_rejects_scalar_json_with_a_validation_error(monkeypatch):
    from apps.inventory import views_consumables

    space = SimpleNamespace(pk=1)
    monkeypatch.setattr(views_consumables, "_space", Mock(return_value=space))
    monkeypatch.setattr(views_consumables, "require_action", Mock())
    request = APIRequestFactory().post("/consume", data="123", content_type="application/json")
    force_authenticate(request, user=object())
    view = ConsumableUseView.as_view(permission_classes=[], throttle_classes=[])

    response = view(request, makerspace_id=1, pk=2)

    assert response.status_code == 400
    assert response.data["non_field_errors"][0].code == "invalid"


def test_scanner_does_not_offer_checkout_for_event_only_or_consumable_items():
    for product in (_product(event_only=True), _product(is_consumable=True)):
        assert api_views_eligibility._product_checkout_eligible(product, require_public=True) is False
        assert api_views_eligibility._product_checkout_eligible(product, require_public=False) is False


def test_raced_external_qr_assignment_replays_same_target(monkeypatch):
    target, space = SimpleNamespace(id=2), SimpleNamespace(id=1)
    holder = SimpleNamespace(status=QrCode.Status.ACTIVE, target_type=QrCode.TargetType.PRODUCT, target_id=target.id)
    audit = Mock()
    monkeypatch.setattr(external_qr.transaction, "atomic", nullcontext)
    monkeypatch.setattr(external_qr, "value_holder", Mock(side_effect=[None, holder]))
    monkeypatch.setattr(external_qr, "active_qr_for", Mock(return_value=None))
    monkeypatch.setattr(external_qr, "is_foreign_payload", Mock(return_value=False))
    monkeypatch.setattr(QrCode.objects, "create", Mock(side_effect=IntegrityError))
    monkeypatch.setattr(external_qr.audit, "record", audit)

    assert external_qr.assign_external_qr(
        object(), space, "label", QrCode.TargetType.PRODUCT, target, source="scanner",
    ) == (holder, False)
    audit.assert_not_called()


def test_external_qr_checks_printability():
    with pytest.raises(external_qr.ValidationError) as exc:
        external_qr.clean_value("Label\u0085Part")
    assert exc.value.status_code == 400
    assert exc.value.detail["value"][0].code == "invalid"


def test_unknown_qr_target_type_is_concealed():
    with pytest.raises(Http404) as exc:
        qr_target_payload(SimpleNamespace(target_type="legacy"))
    assert exc.value.args == ()


def test_batch_qr_lookup_gives_payload_matches_priority():
    generated = SimpleNamespace(source=QrCode.Source.SPACEWORKS, payload="label")
    external = SimpleNamespace(source=QrCode.Source.EXTERNAL, payload="internal", external_value="label")
    assert by_scanned_key([generated, external]) == {"label": generated, "internal": external}


def test_external_qr_rejects_empty_create_product_alongside_asset_id():
    serializer = ExternalQrAssignSerializer(data={
        "makerspace_id": 1, "value": "Label", "asset_id": 2, "create_product": {},
    })
    assert not serializer.is_valid()
    assert serializer.errors["create_product"][0].code == "empty"


def test_inventory_control_revoke_skips_member_cards(monkeypatch):
    revoke = Mock()
    monkeypatch.setattr(box_admin, "revoke_qr_code", revoke)
    card = SimpleNamespace(target_type=QrCode.TargetType.MEMBER_CARD)
    box_admin.QrCodeAdmin.revoke_selected(Mock(), SimpleNamespace(user=object()), [card])
    revoke.assert_not_called()


def test_qr_scan_rechecks_actor_under_write_boundary(monkeypatch):
    actor = Mock()
    qr = SimpleNamespace(makerspace_id=1)
    monkeypatch.setattr(services_scans, "makerspace_write_boundary", Mock(return_value=nullcontext({1: object()})))
    monkeypatch.setattr(services_scans, "require_module", Mock())
    action = Mock(side_effect=PermissionDenied)
    monkeypatch.setattr(services_scans, "require_action", action)

    with pytest.raises(PermissionDenied) as exc:
        services_scans.record_scan(actor, qr, "inventory_check", module="qr_management")

    assert exc.value.status_code == 403
    assert exc.value.detail.code == "permission_denied"
    actor.refresh_from_db.assert_called_once_with()
    action.assert_called_once_with(actor, services_scans.rbac.Action.MANAGE_QR, 1)


def test_inventory_procurement_drafts_run_in_robust_callbacks(monkeypatch):
    on_commit = Mock()
    monkeypatch.setattr(auto_drafts.transaction, "on_commit", on_commit)
    auto_drafts.schedule_product(1)
    auto_drafts.schedule_consumable(2)
    assert [call.kwargs for call in on_commit.call_args_list] == [{"robust": True}, {"robust": True}]
