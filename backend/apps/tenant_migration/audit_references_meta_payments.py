"""Audit meta references for refunds and loan charges (forward plan phase 6).

Split from `audit_references_meta.py` to keep that file under the size ceiling; the
entries are merged into `AUDIT_META_REFERENCES` there. Every id here remaps: the
Payment, Refund and HardwareRequest rows all travel in a tenant archive.
"""

from .audit_references_targets import AuditReference, AuditReferenceDisposition
from apps.audit.constants import PAYMENT_PAID_OFFLINE_ACTION

R = AuditReferenceDisposition.REMAP

_REFUND_ACTIONS = ("payment.refund_requested", "payment.refunded", "payment.refund_failed", "payment.refund_recorded", "payment.refund_amended",
                   "payment.refund_reversed_by_provider", "payment.refund_duplicate", "payment.refund_place_named")
_LOAN_ACTIONS = ("loan.deposit_raised", "loan.late_fee_raised")


def _edges(model, pairs):
    return {edge: AuditReference(R, model) for edge in pairs}


#: Settlement receipts are audited too, and their primary keys are semantic references
#: like any other: left undeclared they would survive a Lane D import as stale SOURCE
#: ids inside immutable audit metadata, pointing at whatever row happened to take that
#: number on the target.
_SETTLEMENT_ACTIONS = (PAYMENT_PAID_OFFLINE_ACTION, "payment.settlement_amended")

#: Refund-case decisions name the case, its payment and (on approval) the refund raised.
_CASE_ACTIONS = ("payment.refund_case_opened", "payment.refund_case_updated", "payment.refund_case_approved",
                 "payment.refund_case_approval_failed", "payment.refund_case_declined",
                 "payment.refund_case_withdrawn", "payment.refund_case_voided")


PAYMENT_AUDIT_EDGES = {
    **_edges("hardware_requests.HardwareRequest", [("account.obligation_after_deletion", "request_id")]),
    **_edges("payments.Payment", [("account.obligation_after_deletion", "payment_id")]),
    **_edges("events.EventOrderSeat", [("payment.refund_place_named", "seat_id")]),
    **_edges("payments.Refund", [("payment.refund_amended", "amends_id")]),
    **_edges("payments.Refund", [("payment.refund_reversed_by_provider", "correction_id")]),
    **_edges(
        "payments.ManualSettlement",
        [(action, "settlement_id") for action in _SETTLEMENT_ACTIONS],
    ),
    **_edges(
        "payments.ManualSettlement",
        [("payment.settlement_amended", "amends_id")],
    ),
    **_edges(
        "payments.Payment",
        [(action, "payment_id") for action in (*_REFUND_ACTIONS, *_LOAN_ACTIONS)],
    ),
    **_edges("payments.Refund", [(action, "refund_id") for action in _REFUND_ACTIONS]),
    # Dispatch recovery names the blocked refund; the payment is the audit target, not meta.
    **_edges("payments.Refund", [("payment.refund_dispatch_blocked", "refund_id")]),
    **_edges("payments.RefundCase", [(action, "case_id") for action in _CASE_ACTIONS]),
    **_edges("payments.RefundCase", [("payment.refund_duplicate", "case_id"), ("payment.refund_duplicate", "open_case_id")]),
    **_edges("makerspaces.MembershipPlan", [("payment.refund_policy_updated", "plan_id")]),
    **_edges("payments.Payment", [(action, "payment_id") for action in _CASE_ACTIONS]),
    **_edges("payments.Refund", [(action, "refund_id") for action in
                                 ("payment.refund_case_approved", "payment.refund_case_approval_failed",
                                  "payment.refund_case_voided", "payment.refund_case_opened")]),
    **_edges(
        "hardware_requests.HardwareRequest",
        [(action, "request_id") for action in _LOAN_ACTIONS],
    ),
}
