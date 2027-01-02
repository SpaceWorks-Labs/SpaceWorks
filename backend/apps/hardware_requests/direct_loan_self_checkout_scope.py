"""Self-checkout loans that staff may return from the Direct handouts list (decision 2177, persona-fx-lending-r3 F3).

The list itself shows direct handouts only. A `?id=` deep link (the scanner's "Record return") may also resolve one
CHECKED-OUT self-checkout loan, for exactly the actors the staff return route admits: RETURN_REQUEST in the space,
narrowed to the borrower's member scope. Anyone else gets nothing (no oracle).
"""

from apps.accounts import rbac
from apps.hardware_requests.models import PublicToolLoan
from apps.makerspaces.member_unit_scope import narrow_user_queryset


def returnable_self_checkout_loan(user, makerspace_id, pk):
    """Queryset holding loan `pk` when it is a checked-out self-checkout loan this actor may return, else empty.

    It reads no feature switch: the staff return route takes a checked-out loan with `inventory.self_checkout` off.
    """
    queryset = PublicToolLoan.objects.filter(
        makerspace_id=makerspace_id, pk=pk,
        source=PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT, status=PublicToolLoan.Status.CHECKED_OUT,
    )
    if pk is None or not rbac.can(user, rbac.Action.RETURN_REQUEST, makerspace_id):
        return queryset.none()
    queryset = rbac.scope_by_action(user, rbac.Action.RETURN_REQUEST, queryset)
    return narrow_user_queryset(queryset, user, makerspace_id, "requester_id", rbac.Action.RETURN_REQUEST)
