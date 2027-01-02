"""Unit scope for money (parity O-B3 over O-B1): a unit-scoped staff member sees and records only the charges
of members inside their unit's subtree.

`payer_user_ids` returns None when the actor is not narrowed (superadmin, organisation grant, no scope row, or
the unit switches off -- all decided in `member_unit_scope.unit_paths_for`), otherwise the set of user ids of
the community members in scope. A charge with no member behind it (a guest or anonymous payer) belongs to no
unit, so a scoped actor never sees it, the same way members without a unit are hidden from them. Out of scope
reads as "not found": the row does not exist for this actor.
"""
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.accounts import rbac


def payer_user_ids(actor, makerspace_id, action):
    from apps.makerspaces.member_unit_scope import allowed_user_ids

    return allowed_user_ids(actor, makerspace_id, action)


def narrow_payments(queryset, actor, makerspace_id, action):
    from apps.makerspaces.member_unit_scope import narrow_user_queryset

    return narrow_user_queryset(queryset, actor, makerspace_id, "member_id", action)


def require_payer_in_scope(actor, payment):
    """The charge, or "Payment not found." when its payer is outside the actor's unit: the waive rule,
    for every other service that writes on a charge."""
    payers = payer_user_ids(actor, payment.makerspace_id, rbac.Action.RECORD_PAYMENT)
    if payers is not None and payment.member_id not in payers:
        raise NotFound(gettext("Payment not found."))
    return payment
