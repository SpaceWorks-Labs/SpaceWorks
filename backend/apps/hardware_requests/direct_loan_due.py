"""When a desk handout is due: the space's loan period, or the time staff typed (persona-fx-borrowers F2, F4)."""
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext

from apps.hardware_requests import guest_lending
from apps.hardware_requests.due_policy import effective_due
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.makerspaces.loan_policy import MAX_LOAN_DAYS, loan_days
from apps.makerspaces.local_time import add_local_days


def handout_due(makerspace, borrower, products, due_at=None):
    """The instant the loan is stored with. A typed one is kept as given, or refused; it is never changed silently."""
    now = timezone.now()
    if due_at is None:
        computed = effective_due(makerspace, add_local_days(makerspace, now, loan_days(makerspace, products)))
        return guest_lending.cap_due(makerspace, borrower, computed)  # an on-site guest pass ends the loan
    if due_at <= now:
        raise RequestValidationError(gettext("The due time has already passed. Choose a later one."), code="due_in_past")
    if due_at > add_local_days(makerspace, now, MAX_LOAN_DAYS):
        raise RequestValidationError(
            gettext("A loan can run for %(days)s days at most. Choose an earlier due time.") % {"days": MAX_LOAN_DAYS},
            code="due_too_late")
    return guest_lending.cap_due(makerspace, borrower, due_at, staff_entered=True)


def planned_products(makerspace, *, product_ids=(), asset_ids=(), box_ids=()):
    """The products a handout of these targets would lend, for the due time only: no stock is read or changed."""
    from apps.boxes.models import Box
    boxes = Box.objects.filter(makerspace=makerspace, pk__in=box_ids).values("pk")
    assets = InventoryAsset.objects.filter(
        Q(pk__in=asset_ids) | Q(box__in=boxes, status=InventoryAsset.Status.AVAILABLE), makerspace=makerspace)
    return InventoryProduct.objects.filter(
        Q(pk__in=product_ids) | Q(pk__in=assets.values("product_id"))
        | Q(box__in=boxes, tracking_mode=TrackingMode.QUANTITY, available_quantity__gt=0),
        makerspace=makerspace, is_archived=False).select_related("category")
