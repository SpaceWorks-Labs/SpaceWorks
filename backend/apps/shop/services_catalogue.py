"""Catalogue writes (`MANAGE_SHOP`): products, variants, kit parts and stock movements.

Products and variants are archived, never deleted (orders keep pointing at what was sold).
A product with no options keeps one default variant. A variant may draw on an inventory
item consumable only with `shop.consumable_link` on (Q-S11) -- never a lendable tool. A
kit's bundle parts need `shop.bundles` (Q-S12). Stock moves only through the availability
module. Every write is audited with a literal action.
"""

from django.utils.translation import gettext
import re
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspaces
from apps.audit import services as audit
from apps.makerspaces.platform import feature_enabled
from apps.payments.models import MakerspacePaymentSettings
from apps.payments.money import exponent_ok

from .errors import ShopRefused
from .models import ShopKitComponent, ShopProduct, ShopVariant
from .unit_scope import require_price_change

PRODUCT_FIELDS = ("kind", "name", "description", "category", "is_public", "is_active", "sort_order", "unit",
                  "max_per_order", "members_only", "show_exact_stock", "tax_rate_bps", "hsn_code", "bundle_mode")
VARIANT_FIELDS = ("name", "options", "sku", "price", "reorder_point", "is_active", "sort_order")
HSN = re.compile(r"[0-9]{4,8}")


def _slug(space, wanted, name, exclude=None):
    base = slugify(wanted or name)[:70] or "item"
    slug, n = base, 2
    rows = ShopProduct.objects.filter(makerspace=space)
    if exclude is not None:
        rows = rows.exclude(pk=exclude)
    while rows.filter(slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def _check_product(product, values):
    if values.get("hsn_code") and not HSN.fullmatch(values["hsn_code"]):
        raise ShopRefused("variant_invalid", gettext("An HSN code is 4 to 8 digits."))
    if values.get("bundle_mode", product.bundle_mode) and values.get("kind", product.kind) != ShopProduct.Kind.KIT:
        raise ShopRefused("variant_invalid", gettext("Only a kit can be sold as a bundle of its parts."))


def _linked(space, product_id):
    if product_id in (None, ""):
        return None
    if not feature_enabled(space, "shop.consumable_link"):
        raise ShopRefused("link_invalid", gettext("Selling inventory consumables is switched off."))
    from apps.inventory.models import InventoryProduct, TrackingMode
    item = InventoryProduct.objects.filter(pk=product_id, makerspace=space, is_consumable=True, is_archived=False,
                                           tracking_mode=TrackingMode.QUANTITY).first()
    if item is None:
        raise ShopRefused("link_invalid", gettext("Choose a consumable of this space; lendable tools are never sold."))
    return item


def _check_options(options):
    if not isinstance(options, dict) or len(options) > 3 or any(
            not isinstance(k, str) or not isinstance(v, str) or len(k) > 40 or len(v) > 40 for k, v in options.items()):
        raise ShopRefused("variant_invalid", gettext("Options are up to three short name/value pairs, e.g. size: M."))


def _save_variant(space, product, data, actor, variant=None):
    created = variant is None
    if created and data.get("price") is None:  # a PATCH is partial, but a new variant is not
        raise ValidationError({"price": gettext("Enter a price for the new variant.")})
    touched = [name for name in VARIANT_FIELDS if name in data]
    currency = MakerspacePaymentSettings.for_makerspace(space).default_currency
    if "price" in data:
        if not exponent_ok(data["price"], currency):
            raise ValidationError({"detail": gettext("This amount has more decimals than the currency allows."),
                                   "field": "price"}, code="invalid_amount_precision")
    if created:
        variant = ShopVariant(makerspace=space, product=product)
    else:  # fix839: re-read under lock so a stale copy never overwrites on_hand/archive columns
        variant = ShopVariant.objects.select_for_update().get(pk=variant.pk)
    previous_price = None if created else str(variant.price)
    if "price" in data:
        require_price_change(actor, space.pk, None if created else variant.price, Decimal(str(data["price"])))
    for name in touched:
        setattr(variant, name, data[name])
    _check_options(variant.options or {})
    if "linked_product_id" in data:
        linked = _linked(space, data["linked_product_id"])
        if variant.pk and variant.held and (linked.pk if linked else None) != variant.linked_product_id:
            # Flow audit FLOW-MONEY: checkouts hold units of the CURRENT source. Re-pointing or unlinking now would make
            # their settlement sell from a stock that never held them (own stock driven below zero, or the wrong consumable).
            raise ShopRefused("link_held", gettext("Checkouts in progress hold this item's stock. Wait for them to finish "
                                                   "or cancel them before changing what it draws on."), held=variant.held)
        if linked is not None and variant.pk and variant.on_hand:
            raise ShopRefused("link_invalid", gettext("Sell or count out this item's own stock before linking it."))
        variant.linked_product = linked
        touched.append("linked_product")
    if variant.sku and ShopVariant.objects.filter(makerspace=space, sku=variant.sku).exclude(pk=variant.pk).exists():
        raise ShopRefused("variant_invalid", gettext("That SKU is already used in this shop."))
    if created:
        variant.save()
    else:
        variant.save(update_fields=touched)
    audit.record(actor, "shop.variant_created" if created else "shop.variant_updated",
                 makerspace=space, target=variant,
                 meta={"variant_id": variant.pk, "product_id": product.pk, "price": str(variant.price),
                       "previous_price": previous_price, "currency": currency, "linked": bool(variant.linked_product_id)})
    return variant


def _components(space, product, rows, actor):
    if not rows:
        product.components.all().delete()
        return
    from .gates import require_feature

    require_feature(space, "shop.bundles")  # 404 feature_disabled, the shared SurfaceOff (448/656)
    ids = [int(row["variant_id"]) for row in rows]
    if len(ids) != len(set(ids)):
        raise ShopRefused("variant_invalid", gettext("Duplicate IDs are not allowed."))
    parts = {v.pk: v for v in ShopVariant.objects.filter(makerspace=space, pk__in=ids, archived_at__isnull=True)
             .exclude(product=product).exclude(product__bundle_mode=True)}
    if len(parts) != len(ids):
        raise ShopRefused("variant_invalid", gettext("A bundle part must be another item of this shop."))
    product.components.all().delete()
    ShopKitComponent.objects.bulk_create([
        ShopKitComponent(makerspace=space, kit=product, component=parts[int(r["variant_id"])],
                                                           quantity=max(int(r.get("quantity") or 1), 1)) for r in rows])


@transaction.atomic
def save_product(space, data, *, actor, product=None):
    """Create or update a product, its variants (by id) and its bundle parts."""
    from apps.makerspaces.guards import require_module_locked
    from .gates import write_allowed
    space = require_module_locked(space, "shop")
    write_allowed(space)
    values = {name: data[name] for name in PRODUCT_FIELDS if name in data}
    created = product is None
    if created:
        from apps.managed_hosting.extra_quotas import check_extra_quota
        check_extra_quota(space, "shop_products")  # decision 284: typed 409 shop_products_quota_reached
    if created:
        product = ShopProduct(makerspace=space, created_by=actor)
    else:  # fix839: re-read under lock, then write only the columns this call changes
        product = ShopProduct.objects.select_for_update().get(pk=product.pk)
        from .bundle_guard import require_bundle_shape_free
        require_bundle_shape_free(space, product, values, data.get("components"))
    _check_product(product, values)
    if "tax_rate_bps" in values:
        require_price_change(actor, space.pk, product.tax_rate_bps, values["tax_rate_bps"])
    touched = list(values)
    for name, value in values.items():
        setattr(product, name, value)
    if created or "slug" in data:
        product.slug = _slug(space, data.get("slug"), product.name, exclude=product.pk)
        touched.append("slug")
    if created:
        product.save()
    else:
        product.save(update_fields=[*touched, "updated_at"])
    variants = data.get("variants")
    if variants is None and created:
        variants = [{"name": "Standard", "price": data.get("price", 0)}]
    existing = {v.pk: v for v in product.variants.all()}
    for row in variants or ():
        variant = existing.get(row.get("id"))
        if "id" in row and variant is None:
            raise ShopRefused("variant_invalid", gettext("Choose live items from this shop."))
        _save_variant(space, product, row, actor, variant)
    meta = {"product_id": product.pk, "kind": product.kind, "is_public": product.is_public}
    if "components" in data:
        meta["components_before"] = list(product.components.order_by("component_id").values("component_id", "quantity"))
        _components(space, product, data["components"] or [], actor)
        meta["components_after"] = list(product.components.order_by("component_id").values("component_id", "quantity"))
    audit.record(actor, "shop.product_created" if created else "shop.product_updated",
                 makerspace=space, target=product, meta=meta)
    return product


@transaction.atomic
def archive_product(product, *, actor):
    lock_makerspaces((product.makerspace_id,), role="write")
    product = ShopProduct.objects.select_for_update().get(pk=product.pk)
    if product.archived_at is not None:  # flow audit FLOW-MONEY: archiving is terminal, so a repeat is a no-op (no re-stamp, one audit)
        return product
    now = timezone.now()
    product.archived_at, product.is_active = now, False
    product.save(update_fields=["archived_at", "is_active", "updated_at"])
    product.variants.filter(archived_at__isnull=True).update(archived_at=now, is_active=False)
    audit.record(actor, "shop.product_archived", makerspace=product.makerspace, target=product,
                 meta={"product_id": product.pk})
    return product


@transaction.atomic
def archive_variant(variant, *, actor):
    lock_makerspaces((variant.makerspace_id,), role="write")
    variant = ShopVariant.objects.select_for_update().get(pk=variant.pk)
    if variant.archived_at is not None:  # a repeat archive is a no-op, like archive_product
        return variant
    variant.archived_at, variant.is_active = timezone.now(), False
    variant.save(update_fields=["archived_at", "is_active"])
    audit.record(actor, "shop.variant_archived", makerspace=variant.makerspace, target=variant,
                 meta={"variant_id": variant.pk, "product_id": variant.product_id})
    return variant


@transaction.atomic
def move_stock(variant, *, actor, kind, quantity=None, reason="", idempotency_key="", counted=None):
    """`restock` (+quantity) or an adjustment (count/damage/internal_use, signed delta). A count
    may give `counted`, what is on the shelf, instead of a delta."""
    from apps.inventory.availability import InsufficientStock, adjust_shop_stock, restock_shop
    from .gates import write_allowed
    from apps.audit.command_retry import repeated
    from .services_returns import mutation_retry

    write_allowed(variant.makerspace_id)
    lock_makerspaces((variant.makerspace_id,), role="write")
    variant = ShopVariant.objects.select_for_update().get(pk=variant.pk, makerspace_id=variant.makerspace_id)
    action = "shop.stock_restocked" if kind == "restock" else "shop.stock_adjusted"
    prior, retry_meta = mutation_retry(variant, actor=actor, key=idempotency_key,
                                       actions=("shop.stock_restocked", "shop.stock_adjusted"),
                                       payload=[kind, int(quantity), reason] if counted is None
                                       else [kind, "counted", int(counted), reason])
    if prior is not None:
        return repeated(variant, prior.created_at)
    try:
        if kind == "restock":
            row = restock_shop(variant, int(quantity), actor=actor, reason=reason)
        else:
            before = variant.on_hand
            row = adjust_shop_stock(variant, int(quantity or 0), kind=kind, actor=actor, reason=reason,
                                    counted=None if counted is None else int(counted))
            if counted is not None:
                quantity = row.on_hand - before
    except InsufficientStock as exc:
        raise ShopRefused("out_of_stock", str(exc) or "Stock cannot go below zero or below what is held.") from None
    audit.record(actor, action, makerspace=variant.makerspace, target=row,
                 meta={"variant_id": row.pk, "kind": kind, "quantity": int(quantity), "on_hand": row.on_hand,
                       **retry_meta})
    return row
