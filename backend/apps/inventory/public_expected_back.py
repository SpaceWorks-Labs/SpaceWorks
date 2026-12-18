"""Public expected-back date (inventory.expected_back, inventory D16).

Only for an item that opts in, whose public availability is not hidden and that has
nothing free right now: the local DATE of the earliest due-back among its open loans.
Never who holds it, how many are out, or a time of day, so it adds one derived date to
the public page and nothing about any borrower.
"""

from apps.makerspaces.platform import feature_enabled
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES
from apps.inventory.availability import outstanding_request_items
from django.db.models import DateTimeField, OuterRef, Subquery, Value

FEATURE = "inventory.expected_back"
OUT = ACTIVE_LOAN_STATUSES


def with_expected_back(queryset, makerspace):
    """Resolve the page's dates in the catalogue query rather than a query per item."""
    if not feature_enabled(makerspace, FEATURE):
        return queryset.annotate(_expected_back_due=Value(None, output_field=DateTimeField()))
    due_dates = _due_items(makerspace.pk, OuterRef("pk")).order_by("request__return_due_at")
    return queryset.annotate(_expected_back_due=Subquery(due_dates.values("request__return_due_at")[:1]))


def _due_items(makerspace_id, product_id):
    from apps.hardware_requests.models import HardwareRequestItem

    return outstanding_request_items(HardwareRequestItem.objects.filter(
        request__makerspace_id=makerspace_id, request__status__in=OUT,
        request__return_due_at__isnull=False, product_id=product_id,
    ))


def expected_back_on(product, cache):
    if not getattr(product, "public_show_expected_back", False) or product.available_quantity > 0:
        return None
    if product.public_availability_mode == "hidden" or product.event_only:
        return None
    from apps.makerspaces.local_time import to_local

    if hasattr(product, "_expected_back_due"):
        due = product._expected_back_due
    else:
        key = ("expected_back", product.makerspace_id)
        if key not in cache:
            cache[key] = feature_enabled(product.makerspace, FEATURE)
        if not cache[key]:
            return None
        due = (_due_items(product.makerspace_id, product.pk).order_by("request__return_due_at")
               .values_list("request__return_due_at", flat=True).first())
    if due is None:
        return None
    return to_local(product.makerspace, due).date()
