"""Validate the entire physical checkout before any box contents move."""

from collections import Counter

from django.db.models import Q
from django.utils.translation import gettext

from apps.boxes.models import Box, QrCode
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.inventory.event_only import refuse_event_only
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode


def _ineligible_contents():
    return RequestValidationError(
        gettext("This box contains items that cannot be checked out together. Check its contents first."),
        code="box_contents_ineligible",
    )


def box_checkout_contents(box, *, require_public, lock=False):
    if Box.objects.filter(parent=box, makerspace_id=box.makerspace_id).exists():
        raise _ineligible_contents()

    assets = InventoryAsset.objects.filter(
        box=box, makerspace_id=box.makerspace_id, status=InventoryAsset.Status.AVAILABLE,
    ).order_by("pk")
    if lock:
        assets = assets.select_for_update()
    assets = list(assets)

    asset_counts = Counter(asset.product_id for asset in assets)
    products = InventoryProduct.objects.filter(makerspace_id=box.makerspace_id).filter(
        Q(pk__in=asset_counts) | Q(box=box, available_quantity__gt=0, tracking_mode=TrackingMode.QUANTITY),
    ).order_by("pk")
    if lock:
        products = products.select_for_update()
    products = list(products)

    if (
        any(product.is_archived or product.is_consumable for product in products)
        or (require_public and (
            any(not product.is_public or not product.public_self_checkout_enabled for product in products)
            or any(not asset.public_self_checkout_enabled for asset in assets)
        ))
        or any(asset_counts[product.pk] + (product.tracking_mode == TrackingMode.QUANTITY) > product.available_quantity
               for product in products)
        or any(product.tracking_mode != TrackingMode.INDIVIDUAL for product in products if asset_counts[product.pk])
        or set(asset_counts) - {product.pk for product in products}
    ):
        raise _ineligible_contents()
    refuse_event_only(products)

    # A tracked unit leaves only on its own active label (fork PT-22). Quantity stock is
    # identified by the box label alone, so it never needs a per-product label here.
    targets = {asset.pk for asset in assets}
    labels = set(QrCode.objects.filter(
        target_type=QrCode.TargetType.ASSET, target_id__in=targets,
        makerspace_id=box.makerspace_id, status=QrCode.Status.ACTIVE,
    ).values_list("target_id", flat=True))
    if targets - labels:
        raise _ineligible_contents()
    return assets, products


def container_subtree_ids(makerspace, container):
    ids = [container.pk]
    frontier = ids[:]
    while frontier:
        frontier = list(Box.objects.filter(parent_id__in=frontier, makerspace=makerspace)
                        .exclude(pk__in=ids).values_list("pk", flat=True))
        ids.extend(frontier)
    return ids
