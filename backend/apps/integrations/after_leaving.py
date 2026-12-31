"""The few messages a person still gets after leaving a space (decision 2426).

Membership matters end with the membership: a card revoked or renewed, a permission, a staff broadcast. What concerns
the person's own money or claim does not. Somebody who left is told it as somebody who never was a member is. The list
is deliberately short; every entry says why. Nothing here reaches a merged, deleted or blocked account, and the module
switch of the matter itself still counts.

"""
from django.utils.translation import gettext

from . import recipients_owners
from .recipients_owners import owner_accounts, owner_membership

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
    return recipients_owners.eligible_owner(space, envelope.recipient_id) or still_told(space, envelope)


def _listed(envelope):
    return (envelope.source_kind, envelope.event) in KEEPS and envelope.audience != "staff"


def outside(envelope):
    """A listed message to somebody with no active membership here, who left or never joined. Neither has this
    space's inbox as a matter of course, so the space's e-mail cell and channel switch are not asked (2426)."""
    if not _listed(envelope):
        return False
    membership = owner_membership(envelope.makerspace, envelope.recipient_id)
    return membership is None or membership.status != "active"


def _left(envelope):
    if not _listed(envelope):
        return False
    membership = owner_membership(envelope.makerspace, envelope.recipient_id)
    return membership is not None and membership.status != "active"


def mail_only(envelope):
    """Somebody who left can no longer open this space's inbox, so the message has to go by e-mail."""
    return (["email"], False) if _left(envelope) else None


def openable(envelope, rendered):
    """No link into a space's pages for somebody who left, and no text that sends them to a page: whom to ask."""
    if not _left(envelope):
        return rendered
    fact = _fact(envelope)
    if fact:
        ask = gettext("If you have a question, ask the staff of %(space)s.") % {"space": envelope.makerspace.name}
        rendered = {**rendered, "text": f"{fact} {ask}", "html": ""}
    return {**rendered, "link": ""}


def _fact(envelope):
    """What happened, for the messages whose usual text says to open a page. The others already say whom to ask."""
    kind = envelope.source_kind
    if kind not in ("event.reimbursement", "payments.ledger", "payments.refund_case"):
        return ""
    space = {"space": envelope.makerspace.name}
    if kind == "event.reimbursement":
        return gettext("A step in your travel support at %(space)s could not be completed.") % space
    if kind == "payments.ledger":
        from apps.payments import notifications_p2 as ledger
        payment = ledger._row(envelope)
        paid = ledger.payment_subject(payment, audience="requester", refund=ledger._refund(envelope, payment))
        return gettext("A refund of %(amount)s %(currency)s for your payment #%(id)s at %(space)s has been "
                       "recorded.") % {**space, "amount": paid.amount, "currency": paid.currency, "id": paid.id}
    if kind == "payments.refund_case":
        from apps.payments import notifications_refund_cases as cases
        subject = cases._subject(cases._row(envelope), "requester", envelope.event)
        if envelope.event == "refund_case_opened_member":
            return gettext("Your payment for %(name)s at %(space)s will be reviewed for a refund. The staff will "
                           "confirm the amount.") % {**space, "name": subject.name}
        values = {**space, "amount": subject.amount, "currency": subject.currency, "id": subject.id}
        if envelope.event == "refund_request_approved":
            return gettext("Your refund request for payment #%(id)s at %(space)s was approved, for %(amount)s "
                           "%(currency)s.") % values
    return gettext("Your refund request for payment #%(id)s at %(space)s was declined.") % values
