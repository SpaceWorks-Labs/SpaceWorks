"""The few messages a person still gets after leaving a space (decision 2426).

Membership matters end with the membership: a card revoked or renewed, a permission, a staff broadcast. What concerns
the person's own money or claim does not. Somebody who left is told it as somebody who never was a member is. The list
is deliberately short; every entry says why. Nothing here reaches a merged, deleted or blocked account, and the module
switch of the matter itself still counts.
"""
from .recipients_owners import eligible_owner, owner_accounts, owner_membership

MONEY = "money"  # also past a personal mute of membership notices
OWN = "own"  # an active member's own mute still counts

KEEPS = {
    ("payments.price_drop", "price_drop_settled"): MONEY,  # money owed to them
    ("payments.ledger", "refund_issued"): MONEY,  # their refund was paid
    ("payments.refund_case", "refund_request_approved"): MONEY,  # the answer to their refund
    ("payments.refund_case", "refund_request_declined"): MONEY,
    ("payments.refund_case", "refund_case_opened_member"): MONEY,  # their money is being reviewed
    ("event.reimbursement", "reimbursement.deadline_failed"): MONEY,  # their travel money is stuck
    ("members.lost_found", "lost_found_claim_declined"): OWN,  # the answer to their own claim
    ("members.guardian_consent", "guardian_consent_ended"): OWN,  # a consent they signed or that concerns them
}


def still_told(space, envelope):
    """Past the membership gate for a listed message; False for everything else."""
    kind = KEEPS.get((envelope.source_kind, envelope.event))
    if kind is None or not owner_accounts().filter(
            pk=envelope.recipient_id, merged_into__isnull=True, retired_at__isnull=True).exists():
        return False
    membership = owner_membership(space, envelope.recipient_id)
    return kind == MONEY or membership is None or membership.status != "active"


def admits(space, envelope):
    return eligible_owner(space, envelope.recipient_id) or still_told(space, envelope)


def _left(envelope):
    if (envelope.source_kind, envelope.event) not in KEEPS:
        return None
    membership = owner_membership(envelope.makerspace, envelope.recipient_id)
    return membership is not None and membership.status != "active"


def mail_only(envelope):
    """Somebody who left can no longer open this space's inbox, so the message has to go by e-mail."""
    return (["email"], False) if _left(envelope) else None


def openable(envelope, rendered):
    """No link into a space's pages for somebody who left: the page would refuse them. The text stands alone."""
    return {**rendered, "link": ""} if _left(envelope) else rendered
