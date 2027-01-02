"""Requests-hub sources for borrowing (hardware requests): decide, hand out, take back.

Three types, one per action, so a Handover desk (issue/return only) never sees the accept/reject queue and an
approver who cannot issue never sees the hand-out queue. Rows go through `rbac.scope_by_action` for the very
action the type stands for; the switch is `loans.enabled`, the same one the dashboard counters use.
"""

from django.utils.formats import number_format
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.inventory.availability_projections import item_outstanding
from apps.makerspaces.platform import feature_enabled, module_enabled

from .registry import Source, hub_row
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES

A = rbac.Action


def _loans_on(space):
    # The dashboard counters' switch plus the module the request queues themselves require.
    return feature_enabled(space, "loans.enabled") and module_enabled(space, "request_workflow")


def _requests(actor, action, space, statuses):
    from apps.hardware_requests.models import HardwareRequest

    rows = HardwareRequest.objects.filter(makerspace=space, status__in=statuses)
    return rbac.scope_by_action(actor, action, rows).select_related("requester").prefetch_related("items__product")


def _title(request):
    names = [item.product.name for item in request.items.all() if item.product_id]
    if not names:
        return ""
    return ", ".join(names[:2]) + (f" +{len(names) - 2}" if len(names) > 2 else "")


def _quantity_summary(request, queue):
    quantities = {
        "pending": lambda item: item.requested_quantity,
        "accepted": lambda item: item.accepted_quantity,
        "active": item_outstanding,
    }
    lines = [(item.product.name, quantities[queue](item)) for item in request.items.all() if item.product_id]
    return ", ".join(gettext("{quantity} × {product}").format(quantity=number_format(count), product=name)
                     for name, count in lines if count)


def _project(source, queue, due=False):
    def project(request, now):
        return hub_row(source(), request, title=_title(request), status=request.status, subtitle=_quantity_summary(request, queue),
                       created_at=request.created_at, requester=request.requester,
                       due_at=request.return_due_at if due else None, now=now,
                       # DEEP-UX-1's stable link: `requests?id=` finds the request in whichever queue holds it.
                       tab="requests", filters={"id": request.pk})
    return project


def _can_decide(actor, space):
    return _loans_on(space) and (rbac.can(actor, A.ACCEPT_REQUEST, space.pk) or rbac.can(actor, A.REJECT_REQUEST, space.pk))


def _decide_rows(actor, space, now):
    # Either decision admits the row; the inline verbs are then narrowed to the ones the actor holds.
    from apps.hardware_requests.models import HardwareRequest

    action = A.ACCEPT_REQUEST if rbac.can(actor, A.ACCEPT_REQUEST, space.pk) else A.REJECT_REQUEST
    return _requests(actor, action, space, (HardwareRequest.Status.PENDING_APPROVAL,))


def _decide_verbs(actor, space):
    return tuple(verb for verb, action in (("accept", A.ACCEPT_REQUEST), ("reject", A.REJECT_REQUEST))
                 if rbac.can(actor, action, space.pk))


LOAN_REQUEST = Source(
    key="loan_request", area="lending", statuses=("pending_approval",),
    available=_can_decide, queryset=_decide_rows, project=_project(lambda: LOAN_REQUEST, "pending"),
    requester="requester", search=("items__product__name",),
    quick=("accept", "reject"), quick_statuses=("pending_approval",), quick_for=_decide_verbs,
)

LOAN_HANDOUT = Source(
    key="loan_handout", area="lending", statuses=("accepted",),
    available=lambda actor, space: _loans_on(space) and rbac.can(actor, A.ISSUE_REQUEST, space.pk),
    queryset=lambda actor, space, now: _requests(actor, A.ISSUE_REQUEST, space, ("accepted",)),
    project=_project(lambda: LOAN_HANDOUT, "accepted"), requester="requester", search=("items__product__name",),
)

LOAN_RETURN = Source(
    key="loan_return", area="lending", statuses=ACTIVE_LOAN_STATUSES,
    available=lambda actor, space: _loans_on(space) and rbac.can(actor, A.RETURN_REQUEST, space.pk),
    queryset=lambda actor, space, now: _requests(actor, A.RETURN_REQUEST, space, ACTIVE_LOAN_STATUSES),
    project=_project(lambda: LOAN_RETURN, "active", due=True), requester="requester", due="return_due_at",
    search=("items__product__name",),
)

SOURCES = (LOAN_REQUEST, LOAN_HANDOUT, LOAN_RETURN)
