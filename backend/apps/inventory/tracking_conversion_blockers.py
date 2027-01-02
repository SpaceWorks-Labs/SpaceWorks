"""What stops a tracking-mode conversion (decision 1091): read-only, one list of named blockers.

Each blocker is ``{"code", "detail", "count"}`` so the staff UI can tell the person exactly what to
resolve first. Quantity buckets are read, never written: all quantity math stays in the availability
module, and this module only decides whether a conversion may start.
"""

from django.utils.translation import gettext, ngettext

from apps.inventory.models import InventoryAsset, TrackingMode

# (field, code, singular, plural): the sentence is picked with ngettext so one unit reads correctly.
BUCKET_BLOCKERS = (
    ("reserved_quantity", "reserved",
     "{n} unit is reserved for an accepted request or waitlist offer.",
     "{n} units are reserved for accepted requests or waitlist offers."),
    ("issued_quantity", "issued", "{n} unit is out on loan or issued.", "{n} units are out on loan or issued."),
    ("damaged_quantity", "damaged", "{n} unit is marked damaged.", "{n} units are marked damaged."),
    ("lost_quantity", "lost", "{n} unit is marked lost.", "{n} units are marked lost."),
    ("needs_fix_quantity", "needs_fix", "{n} unit is on the fix shelf.", "{n} units are on the fix shelf."),
)
OPEN_REQUEST_STATUSES = ("pending_approval", "accepted", "issued", "partially_returned")
OPEN_STOCKTAKE_STATUSES = ("draft", "counting", "completed", "approved")


def _blocker(code, detail, count):
    return {"code": code, "detail": detail, "count": count}


def conversion_blockers(product, target):
    """Blockers for converting ``product`` (a locked, fresh row) to ``target``; empty means allowed."""
    from apps.hardware_requests.models import HardwareRequestItem, LoanWaitlistEntry, PublicProblemReport
    from apps.operations.models import StocktakeLine
    from apps.shop.models import ShopVariant

    found = []
    for field, code, one, many in BUCKET_BLOCKERS:
        count = getattr(product, field)
        if count:
            found.append(_blocker(code, ngettext(one, many, count).format(n=count), count))

    if target == TrackingMode.INDIVIDUAL and product.is_consumable:
        found.append(_blocker("consumable", gettext("Consumables are quantity-tracked only; clear the consumable flag first."), 1))

    if target == TrackingMode.QUANTITY:
        units = InventoryAsset.objects.filter(product_id=product.pk).exclude(
            status__in=[InventoryAsset.Status.AVAILABLE, InventoryAsset.Status.RETIRED])
        count = units.count()
        # Bucket blockers already name issued/damaged/...; this catches unit rows the buckets drifted from.
        if count and not any(b["code"] in {"reserved", "issued", "damaged", "lost", "needs_fix"} for b in found):
            found.append(_blocker("units_not_in_stock", ngettext("{n} unit is not on the shelf.", "{n} units are not on the shelf.", count).format(n=count), count))

    requests = HardwareRequestItem.objects.filter(
        product_id=product.pk, request__status__in=OPEN_REQUEST_STATUSES).values("request_id").distinct().count()
    if requests:
        found.append(_blocker("open_request", ngettext("{n} open request includes this item.", "{n} open requests include this item.", requests).format(n=requests), requests))

    reports = PublicProblemReport.objects.filter(
        makerspace_id=product.makerspace_id, resolved_at__isnull=True, request__items__product_id=product.pk,
    ).distinct().count()
    if reports:
        found.append(_blocker("open_problem_report", ngettext(
            "{n} open problem report includes this item.",
            "{n} open problem reports include this item.", reports).format(n=reports), reports))

    waitlist = LoanWaitlistEntry.objects.filter(product_id=product.pk, status__in=LoanWaitlistEntry.ACTIVE).count()
    if waitlist:
        found.append(_blocker("waitlist", ngettext("{n} member is on the waitlist.", "{n} members are on the waitlist.", waitlist).format(n=waitlist), waitlist))

    from django.db.models import Q
    stocktakes = StocktakeLine.objects.filter(
        Q(product_id=product.pk) | Q(asset__product_id=product.pk),
        stocktake__status__in=OPEN_STOCKTAKE_STATUSES).values("stocktake_id").distinct().count()
    if stocktakes:
        found.append(_blocker("open_stocktake", ngettext("{n} stocktake in progress counts this item.", "{n} stocktakes in progress count this item.", stocktakes).format(n=stocktakes), stocktakes))

    listings = ShopVariant.objects.filter(linked_product_id=product.pk, archived_at__isnull=True).count()
    if listings:
        found.append(_blocker("shop_listing", ngettext("{n} shop listing draws stock from this item.", "{n} shop listings draw stock from this item.", listings).format(n=listings), listings))
    return found


from rest_framework.exceptions import APIException  # noqa: E402


class TrackingConversionRefused(APIException):
    """409 with a machine-readable ``code`` and, for blocked conversions, the named ``blockers``."""

    status_code = 409
    default_code = "conversion_blocked"

    def __init__(self, code, detail, blockers=None):
        self.detail = {"code": code, "detail": detail, "blockers": blockers or []}


ARCHIVE_BLOCKER_CODES = frozenset({"reserved", "issued", "open_request", "waitlist"})


def archive_blockers(product):
    """What still uses ``product`` (open loans/handouts via the issued bucket, reservations, open requests,
    waitlist offers); empty means it can be archived. Reuses the conversion enumeration (decision 1091)."""
    return [b for b in conversion_blockers(product, product.tracking_mode) if b["code"] in ARCHIVE_BLOCKER_CODES]
