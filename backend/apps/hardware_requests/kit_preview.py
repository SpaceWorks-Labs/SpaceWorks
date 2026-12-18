"""Read-only target lookup for checklist capture, never issues stock."""

from django.conf import settings
from django.http import Http404
from django.utils.translation import gettext
from collections import Counter

from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.boxes.access import inventory_qr_codes
from apps.boxes.models import Box, QrCode
from apps.boxes.qr_lookup import normalize_scanned, scanned_or_404
from apps.hardware_requests.box_checkout import box_checkout_contents
from apps.hardware_requests.kit_checklists import expectations, unique_expectations
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.inventory.event_only import EventOnlyProduct
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.makerspaces.platform import feature_enabled


def preview_targets(actor, makerspace, *, items=(), qr_payloads=(), container_id=None, public=False):
    action = rbac.Action.ISSUE_DIRECT_LOAN
    def scoped(rows):
        if public and actor is None:
            # An account-less borrower (#104): no membership to scope by; the public
            # self-checkout filters below are what bound the preview.
            return rows.filter(makerspace=makerspace)
        return (rbac.scope_by_makerspace(actor, rows) if public else
                rbac.scope_by_action(actor, action, rows)).filter(makerspace=makerspace)

    quantities = Counter()
    box = get_object_or_404(scoped(Box.objects.all()), pk=container_id, is_active=True) if container_id else None
    products = scoped(InventoryProduct.objects.filter(is_archived=False))
    assets = scoped(InventoryAsset.objects.filter(
        status=InventoryAsset.Status.AVAILABLE, product__is_archived=False, product__makerspace=makerspace,
    ))
    strict = public and getattr(settings, "PUBLIC_KIT_PREVIEW_REQUIRE_ELIGIBLE_TARGET", False)
    if public:
        products = products.filter(is_public=True, public_self_checkout_enabled=True)
        assets = assets.filter(public_self_checkout_enabled=True, product__is_public=True,
                               product__public_self_checkout_enabled=True)
    if strict:
        products = products.filter(is_consumable=False, event_only=False, available_quantity__gt=0)
        assets = assets.filter(product__is_consumable=False, product__event_only=False,
                               product__available_quantity__gt=0)
    for entry in items:
        product = get_object_or_404(products, pk=entry["product_id"])
        quantities[product] += entry["quantity"]
    seen = set()
    for payload in map(normalize_scanned, qr_payloads):
        if payload in seen:
            raise ValidationError(gettext("The same QR was scanned more than once."))
        seen.add(payload)
        qr = scanned_or_404(scoped(inventory_qr_codes(QrCode.objects.filter(status=QrCode.Status.ACTIVE))),
                            payload)
        if qr.target_type == QrCode.TargetType.PRODUCT:
            choices = products.exclude(tracking_mode=TrackingMode.INDIVIDUAL) if strict else products
            quantities[get_object_or_404(choices, pk=qr.target_id)] += 1
        elif qr.target_type == QrCode.TargetType.ASSET:
            asset = get_object_or_404(assets.select_related("product"), pk=qr.target_id)
            quantities[asset.product] += 1
        else:
            target = get_object_or_404(scoped(Box.objects.all()), pk=qr.target_id, is_active=True)
            if box and box.pk != target.pk:
                raise ValidationError(gettext("Only one container may be checked out."))
            box = target
            if strict:
                from apps.hardware_requests.handover_boxes import active_public_container_loan_exists, reviewed_box_holder

                if reviewed_box_holder(box) is not None or active_public_container_loan_exists(box):
                    raise Http404()
                try:
                    box_assets, box_products = box_checkout_contents(box, require_public=True)
                except (RequestValidationError, EventOnlyProduct) as exc:
                    raise Http404() from exc
                by_id = {product.pk: product for product in box_products}
                quantities.update(by_id[asset.product_id] for asset in box_assets)
                quantities.update(product for product in box_products if product.tracking_mode == TrackingMode.QUANTITY)
            else:
                quantities.update(asset.product for asset in assets.filter(box=box).select_related("product"))
                quantities.update(products.filter(box=box, tracking_mode=TrackingMode.QUANTITY, available_quantity__gt=0))
    if not feature_enabled(makerspace, "loans.kit_checklist"):
        return []
    groups = [(f"product:{product.pk}", expectations(product.kit_components, product.name, count))
              for product, count in quantities.items()]
    if box:
        groups.append((f"box:{box.pk}", expectations(box.kit_components, box.label)))
    return [row for _owner, rows in unique_expectations(groups) for row in rows]
