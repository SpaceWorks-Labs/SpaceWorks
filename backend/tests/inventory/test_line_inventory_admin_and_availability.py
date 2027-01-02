from unittest.mock import create_autospec
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from PIL import Image

from apps.inventory import admin, admin_bulk_import, admin_image_uploads
from apps.inventory import availability_projections, availability_quantities
from apps.inventory import availability_reservations, availability_shop, categories
from apps.inventory.admin_forms import InventoryProductAdminForm
from apps.inventory.apps import _seed_categories
from apps.inventory.availability_types import InsufficientStock, UnitOwnedStock
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode


def test_generate_qr_keeps_processing_when_one_batch_lookup_fails(monkeypatch):
    first, second = SimpleNamespace(pk=11), SimpleNamespace(pk=12)
    request = SimpleNamespace(
        user=object(),
        POST={"apply": "1", "count": "1", "print_batch_id": "3"},
    )
    control = Mock()
    generate = Mock(side_effect=[Http404("Batch unavailable"), ([object()], None)])
    monkeypatch.setattr(admin.operations_services, "generate_assets_with_qr", generate)

    assert admin.InventoryProductAdmin.generate_qr_assets(control, request, [first, second]) is None
    assert [call.args[1] for call in generate.call_args_list] == [first, second]
    assert control.message_user.call_args_list[0].args == (request, "11: Batch unavailable")
    assert control.message_user.call_args_list[0].kwargs == {"level": messages.ERROR}
    assert control.message_user.call_args_list[1].kwargs == {"level": messages.SUCCESS}


def test_bulk_import_preview_checks_the_same_actor_as_apply(monkeypatch):
    space = SimpleNamespace(id=1)
    rows = [{"Name": "Saw"}]
    upload = object()
    request = SimpleNamespace(
        method="POST", POST={"makerspace": "1"}, FILES={"file": upload},
        user=object(), session=type("Session", (dict,), {})(),
    )
    form = Mock(cleaned_data={"file": upload, "makerspace": space})
    preview = Mock(return_value={"mapping": {"name": "Name"}, "valid": True})
    monkeypatch.setattr(admin_bulk_import, "BulkImportUploadForm", Mock(return_value=form))
    monkeypatch.setattr(admin_bulk_import.bulk_import, "rows_from_upload", Mock(return_value=rows))
    monkeypatch.setattr(admin_bulk_import.bulk_import, "preview_import", preview)
    monkeypatch.setattr(admin_bulk_import, "require_module", Mock())
    monkeypatch.setattr(admin_bulk_import, "_render", Mock())

    admin_bulk_import.bulk_import_view(Mock(), request)

    preview.assert_called_once_with(space, rows, {}, actor=request.user)


def _image_form(data, content_type, filename):
    upload = SimpleUploadedFile(filename, data, content_type=content_type)
    form = InventoryProductAdminForm(instance=InventoryProduct(pk=1))
    form.cleaned_data = {"image_upload": upload, "makerspace": object()}
    return form, upload


def test_control_image_checks_file_contents_before_quota(monkeypatch):
    validate_quota = Mock()
    monkeypatch.setattr(admin_image_uploads, "validate_admin_uploads", validate_quota)
    form, upload = _image_form(b"plain text", "image/png", "photo.png")

    with pytest.raises(ValidationError) as exc:
        form.clean()

    assert exc.value.code == "invalid_image"
    assert upload.tell() == 0
    validate_quota.assert_not_called()


def test_control_accepts_jpeg_alias_and_rewinds_the_upload(monkeypatch):
    buf = BytesIO()
    Image.new("RGB", (1, 1)).save(buf, "JPEG")
    form, upload = _image_form(buf.getvalue(), "image/jpg", "photo.jpg")
    monkeypatch.setattr(admin_image_uploads, "validate_admin_uploads", Mock())

    cleaned = form.clean()

    assert cleaned["_image_mime"] == "image/jpeg"
    assert upload.read() == buf.getvalue()


def test_stock_warnings_use_the_grouped_physical_count(monkeypatch):
    product = SimpleNamespace(
        pk=1, tracking_mode=TrackingMode.INDIVIDUAL, reserved_quantity=1, available_quantity=2,
    )
    monkeypatch.setattr(availability_projections, "_asset_counts", Mock(return_value={
        product.pk: {InventoryAsset.Status.AVAILABLE: 1},
    }))

    warnings = availability_projections.stock_warnings({product.pk: product}, {product.pk: 1})

    assert warnings == [(product, "insufficient_stock", 1)]


def test_count_only_adjustment_checks_the_locked_tracking_mode(monkeypatch):
    from contextlib import nullcontext

    stale = SimpleNamespace(pk=2, makerspace_id=1, tracking_mode=TrackingMode.QUANTITY)
    locked = SimpleNamespace(tracking_mode=TrackingMode.INDIVIDUAL)
    save = Mock()
    monkeypatch.setattr(availability_quantities.transaction, "atomic", nullcontext)
    monkeypatch.setattr(availability_quantities, "lock_makerspaces", create_autospec(availability_quantities.lock_makerspaces))
    monkeypatch.setattr(InventoryProduct.objects, "select_for_update", Mock(return_value=Mock(
        **{"get.return_value": locked},
    )))
    monkeypatch.setattr(availability_quantities, "save_stock_change", save)

    with pytest.raises(UnitOwnedStock, match="Individually tracked"):
        availability_quantities.adjust_quantities(
            stale, delta_available=1, delta_damaged=0, delta_lost=0,
            reason="recount", actor=None, require_quantity_tracking=True,
        )

    save.assert_not_called()


@pytest.mark.parametrize("move", [availability_quantities.issue_available, availability_quantities.return_to_available])
@pytest.mark.parametrize("quantity", [-1, True, 1.5])
def test_stock_move_rejects_invalid_quantity_without_mutating_stock(monkeypatch, move, quantity):
    product = SimpleNamespace(pk=1, available_quantity=2, issued_quantity=3)
    save = Mock()
    monkeypatch.setattr(availability_quantities, "connection", SimpleNamespace(in_atomic_block=True))
    monkeypatch.setattr(availability_quantities, "save_stock_change", save)

    with pytest.raises(InsufficientStock, match="quantity must be a nonnegative integer"):
        move(product, quantity)

    assert (product.available_quantity, product.issued_quantity) == (2, 3)
    save.assert_not_called()


def test_negative_waitlist_hold_leaves_both_buckets_unchanged(monkeypatch):
    product = SimpleNamespace(pk=1, available_quantity=2, reserved_quantity=3)
    save = Mock()
    monkeypatch.setattr(availability_reservations, "save_stock_change", save)

    with pytest.raises(InsufficientStock, match="Reservation quantity cannot be negative"):
        availability_reservations._move(product, -1, to_reserved=True)

    assert (product.available_quantity, product.reserved_quantity) == (2, 3)
    save.assert_not_called()


def test_shop_reorder_callback_is_robust_after_stock_commits(monkeypatch):
    on_commit = Mock()
    monkeypatch.setattr(availability_shop.transaction, "on_commit", on_commit)
    variant = SimpleNamespace(pk=1, reorder_point=2, on_hand=2, linked_product_id=None)

    availability_shop._after_drop(variant, before=3)

    assert on_commit.call_count == 1
    assert on_commit.call_args.kwargs == {"robust": True}


def test_raw_makerspace_fixture_does_not_seed_categories(monkeypatch):
    seed = Mock()
    monkeypatch.setattr(categories, "ensure_default_categories", seed)
    space = object()

    _seed_categories(None, space, created=True, raw=True)
    seed.assert_not_called()

    _seed_categories(None, space, created=True)
    seed.assert_called_once_with(space)
