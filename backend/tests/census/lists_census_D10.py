"""Real, tenant-scoped rows for D10 list adapters; no queryset or paginator doubles."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.utils import timezone

from apps.bookings.models import BookableSpace, Booking
from apps.boxes.models import Box
from apps.hardware_requests.models import HardwareRequest
from apps.inventory.models import Category, InventoryProduct
from apps.makerspaces.models import Makerspace
from apps.operations.models import QrPrintBatch, StocktakeSession, StockTransfer
from apps.payments.models import Payment
from apps.shop.models import ShopOrder, ShopProduct, ShopVariant
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for

ADAPTERS = {
    "public-inventory": "products",
    "public-inventory-categories": "categories",
    "public-makerspaces": "directory",
    "admin-inventory": "products",
    "containers": "containers",
    "stock-transfers": "transfers",
    "stocktakes": "stocktakes",
    "qr-print-batches": "batches",
    "admin-bookable-space-list-create": "rooms",
    "admin-space-booking-list": "bookings",
    "hardware_requests:pending-requests": "requests",
    "hardware_requests:accepted-requests": "request_accepted",
    "hardware_requests:active-loans": "request_issued",
    "hardware_requests:request-history": "request_returned",
    "payment-reconciliation-list": "payments",
    "public-bookable-space-list": "rooms",
    "public-shop-products": "shop_products",
    "admin-shop-products": "shop_products",
    "admin-shop-orders": "shop_orders",
}
DEFECTS = {}


def world(native):
    space, foreign = live_space("d10-list", MODULE_KEYS), live_space("d10-list-foreign", MODULE_KEYS)
    for tenant in (space, foreign):
        tenant.public_site_enabled = True
        tenant.save(update_fields=["public_site_enabled"])
    actor = make_staff(space, username="d10-list-manager")
    return SimpleNamespace(space=space, foreign=foreign, actor=actor, native=native,
                           client=client_for(actor, space, native))


def identity(name, row):
    if name == "public-makerspaces":
        return row["slug"]
    if name == "public-bookable-space-list":
        return str(row["public_token"])
    return row["id"]


def seed(w, kind, count, *, foreign=False, route=None):
    tenant = w.foreign if foreign else w.space
    prefix = "foreign" if foreign else "local"
    labels = [f"{prefix} D10 {i:03d}" for i in range(count)]
    if kind == "products":
        rows = InventoryProduct.objects.bulk_create([InventoryProduct(makerspace=tenant, name=label,
            is_public=True, total_quantity=1, available_quantity=1) for label in labels])
    elif kind == "categories":
        rows = Category.objects.bulk_create([Category(makerspace=tenant, name=label, slug=f"{prefix}-{i}")
                                             for i, label in enumerate(labels)])
        InventoryProduct.objects.bulk_create([InventoryProduct(makerspace=tenant, category=category,
            name=label, is_public=True, total_quantity=1, available_quantity=1)
            for category, label in zip(rows, labels)])
    elif kind == "containers":
        rows = Box.objects.bulk_create([Box(makerspace=tenant, label=label) for label in labels])
    elif kind == "transfers":
        rows = StockTransfer.objects.bulk_create([StockTransfer(makerspace=tenant, source_makerspace=tenant,
            destination_makerspace=tenant, reason=label) for label in labels])
    elif kind == "stocktakes":
        rows = StocktakeSession.objects.bulk_create([StocktakeSession(makerspace=tenant, notes=label) for label in labels])
    elif kind == "batches":
        rows = QrPrintBatch.objects.bulk_create([QrPrintBatch(makerspace=tenant, title=label) for label in labels])
    elif kind == "rooms":
        rows = BookableSpace.objects.bulk_create([BookableSpace(makerspace=tenant, name=label, is_public=True)
                                                 for label in labels])
    elif kind == "bookings":
        room_name = "foreign_room" if foreign else "room"
        room = getattr(w, room_name, None)
        if room is None:
            room = BookableSpace.objects.create(makerspace=tenant, name=prefix + " D10 room", is_public=True)
            setattr(w, room_name, room)
        start = timezone.now() + timedelta(days=3)
        # Booking has encrypted PII: its real manager/save path prepares the keys.
        rows = [Booking.objects.create(space=room, name=label, email=f"{prefix}-{i}@example.test",
            starts_at=start + timedelta(hours=i), ends_at=start + timedelta(hours=i+1), status="confirmed")
            for i, label in enumerate(labels)]
    elif kind == "shop_products":
        rows = ShopProduct.objects.bulk_create([ShopProduct(makerspace=tenant, name=label,
            slug=f"{prefix}-{i}", is_public=True) for i, label in enumerate(labels)])
        ShopVariant.objects.bulk_create([ShopVariant(makerspace=tenant, product=row,
            name="Standard", price=0, on_hand=1) for row in rows])
    elif kind == "shop_orders":
        rows = [ShopOrder.objects.create(makerspace=tenant, channel="online", currency="inr",
            pickup_code=f"D10{prefix[:1]}{i:04d}", status="paid") for i in range(count)]
    elif kind in {"requests", "payments"} or kind.startswith("request_"):
        status = kind.removeprefix("request_") if kind.startswith("request_") else "pending_approval"
        requests = [HardwareRequest.objects.create(makerspace=tenant, requester=w.actor,
            requested_for=label, status=status) for label in labels]
        rows = requests if kind != "payments" else [Payment.objects.create(makerspace=tenant,
            subject_type=Payment.SubjectType.LOAN_RENTAL, subject_id=row.pk, member=w.actor, created_by=w.actor,
            provider="unclaimed", amount=Decimal("1.00"), currency="inr") for row in requests]
    elif kind == "directory":
        rows = Makerspace.objects.bulk_create([Makerspace(name=label, slug=f"d10-directory-{i}",
            public_code=f"Z{i:03d}", public_site_enabled=True) for i, label in enumerate(labels)])
    else:
        raise AssertionError(f"Unclassified adapter: {kind}")
    if route == "public-makerspaces":
        return {row.slug for row in rows}
    if route == "public-bookable-space-list":
        return {str(row.public_token) for row in rows}
    return {row.pk for row in rows}


def kwargs(w, name):
    if name == "public-makerspaces":
        return {}
    if name.startswith("public-"):
        return {"makerspace_slug": w.space.slug}
    if name == "admin-space-booking-list":
        return {"pk": w.room.pk}
    return {"makerspace_id": w.space.pk}
