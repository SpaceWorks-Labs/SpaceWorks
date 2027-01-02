"""Requests-hub sources for money: refunds to decide, "I've paid" claims and offline settlements to confirm, and
event payouts that need finance.

Each reads through the money module's own reach, never a bare makerspace filter: `refund_case_access.visible_cases`
(finance reads every case; each domain owner the cases for charges it raised, machine ones through the role
scope), `area_queue.area_payments` (the subject owner's charges, or every charge for finance), the RECORD_PAYMENT
checker scope with its member-unit narrowing for settlements, and VIEW_FINANCE for payouts.
"""

from apps.accounts import rbac
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.payments.payout_session import full_session

from .registry import Source, hub_row

A = rbac.Action


def _refunds_readable(actor, space):
    from apps.payments.refund_case_access import may_read_queue

    return may_read_queue(actor, space.pk)


def _refunds(actor, space, now):
    from apps.payments.models import RefundCase
    from apps.payments.refund_case_access import visible_cases

    return visible_cases(actor, space.pk).filter(status__in=RefundCase.ACTIVE_STATUSES).select_related(
        "payment__member", "requested_by")


def _refund_verbs(actor, space):
    """VIEW_FINANCE reads every case but decides none; a domain owner decides the cases its charges raised."""
    from apps.payments.reconciliation_authority import SUBJECT_ACTIONS

    held = {subject for subject, action in SUBJECT_ACTIONS.items() if rbac.can(actor, action, space.pk)}
    return lambda case: ("approve", "decline") if case.payment.subject_type in held else ()


REFUND_CASE = Source(
    key="refund_case", area="money", statuses=("open", "approval_failed"),
    available=_refunds_readable, queryset=_refunds, requester="payment__member",
    quick=("approve", "decline"), quick_statuses=("open",), quick_for=_refund_verbs,
    project=lambda row, now: hub_row(REFUND_CASE, row, title="", status=row.status,
                                     created_at=row.created_at, requester=row.payment.member, now=now,
                                     tab="refunds", filters={"refund_status": "open" if row.status == "open" else "all"}),
)


def _claims_available(actor, space):
    from apps.payments.area_queue import owned_subject_types

    return feature_enabled(space, "billing.offline_claims") and owned_subject_types(actor, space.pk) != []


def _claims(actor, space, now):
    from apps.payments.area_queue import area_payments
    from apps.payments.models import PaymentClaim

    return PaymentClaim.objects.filter(makerspace=space, status__in=PaymentClaim.OPEN_STATUSES,
                                       payment__in=area_payments(actor, space.pk)).select_related("claimant")


PAID_CLAIM = Source(
    key="paid_claim", area="money", statuses=("submitted", "awaiting_confirmation"),
    available=_claims_available, queryset=_claims, requester="claimant", search=("reference",),
    project=lambda row, now: hub_row(PAID_CLAIM, row, title=row.reference, status=row.status,
                                     created_at=row.created_at, requester=row.claimant, now=now,
                                     tab="payments", filters={"view": "claims"}),
)


def _settlements(actor, space, now):
    from apps.payments.models import SettlementConfirmation
    from apps.payments.unit_payer_scope import payer_user_ids

    rows = rbac.scope_by_action(actor, A.RECORD_PAYMENT, SettlementConfirmation.objects.filter(
        payment__makerspace=space, status=SettlementConfirmation.Status.AWAITING), field="payment__makerspace_id")
    payers = payer_user_ids(actor, space.pk, A.RECORD_PAYMENT)
    if payers is not None:
        rows = rows.filter(payment__member_id__in=payers)
    # Maker-checker: nobody confirms their own proposal (a DB constraint refuses it), so it is not waiting on them.
    return rows.exclude(proposed_by=actor).select_related("proposed_by", "payment__member")


SETTLEMENT = Source(
    key="settlement_confirmation", area="money", statuses=("awaiting_confirmation",),
    available=lambda actor, space: rbac.can(actor, A.RECORD_PAYMENT, space.pk), queryset=_settlements,
    requester="payment__member", search=("reference",),
    project=lambda row, now: hub_row(SETTLEMENT, row, title=row.reference, status=row.status,
                                     created_at=row.created_at, requester=row.payment.member, now=now,
                                     tab="finance", filters={}),
)


def _payouts(actor, space, now):
    from apps.payments.models import EventPayoutObligation

    from apps.payments.event_payouts import unit_scope

    rows = rbac.scope_by_action(actor, A.VIEW_FINANCE, EventPayoutObligation.objects.filter(
        makerspace=space, state="open"))
    return unit_scope.narrow(rows, actor, space.pk).select_related("owner_member")


EVENT_PAYOUT = Source(
    key="event_payout", area="money", statuses=("open",), status_field="state",
    available=lambda actor, space: rbac.can(actor, A.VIEW_FINANCE, space.pk), queryset=_payouts,
    requester="owner_member", search=("event_title_snapshot",), session=full_session,
    project=lambda row, now: hub_row(EVENT_PAYOUT, row, title=row.event_title_snapshot, status=row.state,
                                     created_at=row.created_at,
                                     requester=row.owner_member, now=now, tab="payments", filters={}),
)

def _shop_orders(actor, space, now):
    from apps.shop.models import ShopOrder

    return rbac.scope_by_action(actor, A.MANAGE_SHOP, ShopOrder.objects.filter(
        makerspace=space, status__in=(ShopOrder.Status.PAID, ShopOrder.Status.UNFULFILLED))).select_related("buyer")


# Paid orders to prepare, and paid orders the stock ran out on (a staff-approved refund is due): the Shop Manager's
# own decisions, linked to DEEP-UX-4's stable `shop?order=` detail.
SHOP_ORDER = Source(
    key="shop_order", area="shop", statuses=("paid", "unfulfilled"),
    available=lambda actor, space: module_enabled(space, "shop") and rbac.can(actor, A.MANAGE_SHOP, space.pk),
    queryset=_shop_orders, requester="buyer", search=("pickup_code",),
    project=lambda row, now: hub_row(SHOP_ORDER, row, title=row.pickup_code, status=row.status,
                                     created_at=row.created_at, requester=row.buyer, now=now, tab="shop",
                                     filters={"order": row.pk}),
)

SOURCES = (REFUND_CASE, PAID_CLAIM, SETTLEMENT, EVENT_PAYOUT, SHOP_ORDER)
