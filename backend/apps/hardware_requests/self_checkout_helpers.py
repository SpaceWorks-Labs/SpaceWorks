
from apps.accounts.account_kind_guards import require_member_account
from collections import Counter

from django.utils import timezone
from django.utils.translation import gettext

from apps.boxes.access import inventory_qr_codes
from apps.boxes.models import Box, QrCode
from apps.boxes.qr_lookup import scanned_q
from apps.hardware_requests.box_checkout import box_checkout_contents
from apps.hardware_requests.handover_boxes import active_public_container_loan_exists, require_reviewed_box_free
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.inventory import availability
from apps.inventory.availability_stock import stock_snapshot
from apps.inventory.event_only import refuse_event_only
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode


def _locked_qr(makerspace, payload):
    # A member-card QR answers exactly like an unknown payload: it is an identity
    # credential, never a loanable target (see `boxes.access.inventory_qr_codes`).
    qr = (
        inventory_qr_codes(QrCode.objects.select_for_update())
        .filter(scanned_q(payload), makerspace=makerspace, status=QrCode.Status.ACTIVE)
        .first()
    )
    if qr is None:
        raise RequestValidationError(gettext("QR code is not active for this makerspace."), "tool_qr_invalid")
    return qr


def _checkout_target(qr, *, require_public=True, stock_before=None):
    if qr.target_type == QrCode.TargetType.PRODUCT:
        product = _eligible_product(
            qr.target_id, qr.makerspace, require_public=require_public
        )
        if product.tracking_mode == TrackingMode.INDIVIDUAL:
            raise RequestValidationError(
                gettext("Individual-tracked products require a scanned asset QR."), "asset_qr_required"
            )
        _issue_product(product, 1, stock_before=stock_before)
        return product.name, {product: 1}, [], None
    if qr.target_type == QrCode.TargetType.ASSET:
        asset = _eligible_asset(
            qr.target_id, qr.makerspace, require_public=require_public
        )
        _issue_product(asset.product, 1, stock_before=stock_before)
        asset.status = InventoryAsset.Status.ISSUED
        asset.save(update_fields=["status", "updated_at"])
        return asset.asset_tag, {asset.product: 1}, [asset.id], None
    if qr.target_type == QrCode.TargetType.BOX:
        return _checkout_box(qr, require_public=require_public, stock_before=stock_before)
    # Never fall through to the box branch: an unknown target's `target_id` is not a
    # Box pk, and reading it as one checks out an unrelated container.
    raise RequestValidationError(gettext("QR code is not active for this makerspace."), "tool_qr_invalid")


def _checkout_box(qr, *, require_public=True, stock_before=None):
    box = Box.objects.select_for_update().filter(pk=qr.target_id, makerspace=qr.makerspace).first()
    if box is None or not box.is_active:
        raise RequestValidationError(gettext("Box is not available for public self-checkout."), "tool_not_eligible")
    require_reviewed_box_free(box, reveal_holder=False)
    if active_public_container_loan_exists(box):
        raise RequestValidationError(gettext("This box is already checked out."))
    assets, products = box_checkout_contents(box, require_public=require_public, lock=True)
    if not products:
        raise RequestValidationError(gettext("Box has no public self-checkout items."))

    asset_counts = Counter(asset.product_id for asset in assets)
    issued_quantities = {}
    for product in products:
        quantity = asset_counts[product.pk] + (product.tracking_mode == TrackingMode.QUANTITY)
        _issue_product(product, quantity, stock_before=stock_before)
        issued_quantities[product] = quantity
    asset_ids = [asset.pk for asset in assets]
    InventoryAsset.objects.filter(pk__in=asset_ids, makerspace_id=box.makerspace_id).update(
        status=InventoryAsset.Status.ISSUED,
    )
    return box.label, issued_quantities, asset_ids, box


def _eligible_product(pk, makerspace, *, require_public=True):
    product = InventoryProduct.objects.select_for_update().filter(pk=pk, makerspace=makerspace).first()
    if product is None or product.is_archived:
        raise RequestValidationError(gettext("Tool is not enabled for public self-checkout."), "tool_not_eligible")
    if product.is_consumable:
        raise RequestValidationError(gettext("Consumables are logged as used, not lent."), "consumable_not_loanable")
    refuse_event_only([product])
    if require_public and (
        not product.is_public or not product.public_self_checkout_enabled
    ):
        raise RequestValidationError(gettext("Tool is not enabled for public self-checkout."), "tool_not_eligible")
    return product


def _eligible_asset(pk, makerspace, *, require_public=True):
    asset = (
        InventoryAsset.objects.select_for_update()
        .select_related("product")
        .filter(pk=pk, makerspace=makerspace)
        .first()
    )
    if asset is None or asset.status != InventoryAsset.Status.AVAILABLE:
        raise RequestValidationError(gettext("Asset is not available for public self-checkout."), "tool_unavailable")
    if require_public and not asset.public_self_checkout_enabled:
        raise RequestValidationError(gettext("Asset is not enabled for public self-checkout."), "tool_not_eligible")
    asset.product = _eligible_product(
        asset.product_id, makerspace, require_public=require_public
    )
    return asset


def _issue_product(product, quantity, *, stock_before=None):
    refuse_event_only([product])  # decision 221b: covers box contents too
    # Friendly public-facing guard (-> 400) before delegating the actual count
    # mutation to the Inventory Availability module, which owns the math.
    if product.available_quantity < quantity:
        raise RequestValidationError(gettext("Tool is not currently available."), "tool_unavailable")
    if stock_before is not None:
        stock_before.setdefault(product.pk, stock_snapshot(product))
    availability.issue_available(product, quantity)


def _issued_request(
    makerspace,
    requester,
    requester_username,
    product_quantities,
    *,
    requester_name="",
    contact_email="",
    contact_phone="",
    return_due_at=None,
    requested_for="Public QR self-checkout",
    issued_by=None,
):
    return _create_issued_request(
        makerspace,
        requester,
        requester_username,
        product_quantities,
        requester_name=requester_name,
        contact_email=contact_email,
        contact_phone=contact_phone,
        return_due_at=return_due_at,
        requested_for=requested_for,
        issued_by=issued_by or requester,
    )


def _create_issued_request(
    makerspace,
    requester,
    requester_username,
    product_quantities,
    *,
    requester_name="",
    contact_email="",
    contact_phone="",
    return_due_at=None,
    requested_for,
    issued_by,
):
    require_member_account(requester)
    # Both issue workflows hold the maker lock until this request and stock commit.
    from apps.managed_hosting.extra_quotas import check_extra_quota
    check_extra_quota(makerspace, "hardware_requests_monthly")
    request = HardwareRequest.objects.create(
        makerspace=makerspace,
        requester=requester,
        requester_username=requester_username,
        requester_name=requester_name.strip(),
        requester_contact_email=contact_email.strip(),
        requester_contact_phone=contact_phone.strip(),
        status=HardwareRequest.Status.ISSUED,
        requested_for=requested_for,
        issued_by=issued_by,
        issued_at=timezone.now(),
        return_due_at=return_due_at,
    )
    HardwareRequestItem.objects.bulk_create(
        [
            HardwareRequestItem(
                request=request,
                product=product,
                requested_quantity=quantity,
                accepted_quantity=quantity,
                issued_quantity=quantity,
            )
            for product, quantity in product_quantities.items()
        ]
    )
    return request


def _return_request_items(request, *, quarantine=False):
    availability.return_self_checkout_items(request, quarantine=quarantine)
