"""Whether a space that erased a guest wrote something about them since (decision 2387).

The erasure blanks rows and leaves them, because loans, payments and passes stay as history. Told by when a row was made and
never by empty text: a guest who gave no name is still known. A row that carries no time of its own,
or only empty ones, is judged by the next row on the way to the person. When no row there has a time, it does not count: it can
be as old as the visit, and what is live or open is asked for by itself (passes, memberships, ``guest_record._open_business``).
A deadline or an expiry says nothing about when a row was made, so a model without a creation time is named in ``MADE``
(test_guest_rows_dates checks that none is missing).
"""

from django.db.models import DateTimeField, Q
from django.utils import timezone

#: Models without a creation time: the columns that say when it happened.
MADE = {
    # What settles older business is as old as the payment it is about.
    **dict.fromkeys(("payments.ManualSettlement", "payments.PaymentClaim", "payments.PaymentDocument", "payments.Refund",
                     "payments.RefundCase"), ("payment__created_at",)),
    "event_reimbursements.ClaimAppeal": ("submitted_at",),
    "event_reimbursements.ClaimDecision": ("decided_at",),
    "event_reimbursements.ClaimRevision": ("submitted_at",),
    "events.ApplicationDecision": ("sent_at",),
    "events.EventAttendanceReply": ("asked_at", "replied_at"),
    "events.EventMemberPresentation": ("consented_at",),
    "events.EventRoleAssignment": ("submitted_at", "approved_at"),
    "events.EventShiftAttendance": ("checked_in_at",),
    "events.EventStageMilestone": ("published_at",),
    "events.HackathonPrizeClaim": ("submitted_at",),
    "events.HackathonTeamMember": ("joined_at",),
    "events.ParticipantSponsorResumeConsent": ("consented_at",),
    "events.StageFormAssignment": ("triggered_at",),
    "events.StageFormResponseRevision": ("submitted_at",),
    "machines.SupervisedParticipant": ("added_at",),
    "machines.SupervisedUse": ("started_at",),
    "makerspaces.GuardianConsent": ("signed_at",),
    "makerspaces.ImportedMemberUnit": ("reviewed_at",),
    "makerspaces.MembershipConsent": ("given_at",),
    "presence.PresenceSession": ("started_at",),
}
#: A message only repeats what another row says.
MESSAGES = {
    "integrations.EmailLog", "integrations.MessagingDelivery", "integrations.NotificationDelivery",
    "integrations.NotificationEnvelope", "integrations.PushDeliveryAttempt", "notifications.MemberPushDelivery",
    "notifications.NotificationInboxRow",
}


def _made(model):
    """The columns that say when a row was made."""
    if model._meta.label in MADE:
        return MADE[model._meta.label]
    times = [field for field in model._meta.concrete_fields if isinstance(field, DateTimeField)]
    made = [field for field in times if field.auto_now_add or field.default is timezone.now]
    return tuple(field.name for field in made or [field for field in times if field.auto_now])


def _since(model, path, when, prefix=""):
    """Q for the rows made after ``when``; ``path`` leads to the person. None when no time is known on the way."""
    names, (step, _, rest) = _made(model), path.partition("__")
    parent = _since(model._meta.get_field(step).related_model, rest, when, f"{prefix}{step}__") if rest else None
    if not names:
        return parent
    newer, empty = Q(), Q()
    for name in names:
        newer |= Q(**{f"{prefix}{name}__gt": when})
        empty &= Q(**{f"{prefix}{name}__isnull": True})
    can_be_empty = all("__" not in name and model._meta.get_field(name).null for name in names)
    return newer | (empty & parent) if parent and can_be_empty else newer


def knows_again(user, makerspace_id, when):
    """True when the space holds a live pass, an active membership or any row about the person made after ``when``."""
    from apps.accounts.account_deletion_discovery import address_tenant_ids, aliases, owned_rows
    from apps.backup.capture_managers import every_row
    from apps.makerspaces.models import GuestPass, MakerspaceMembership

    accounts = aliases(user)
    passes = GuestPass.objects.filter(makerspace_id=makerspace_id, holder__in=accounts, status__in=GuestPass.LIVE_STATUSES)
    memberships = every_row(MakerspaceMembership).filter(makerspace_id=makerspace_id, user__in=accounts, status="active")
    if passes.exists() or memberships.exists():
        return True
    for account in accounts:
        if makerspace_id in address_tenant_ids(account):
            return True
        for model, rows, owners, tenants in owned_rows(account):
            if model._meta.label in MESSAGES:
                continue
            here = Q()
            for path in tenants:
                here |= Q(**{path: makerspace_id})
            for owner in owners:
                newer = _since(model, owner, when)
                if newer is not None and rows.filter(here, newer, **{f"{owner}_id": account.pk}).exists():
                    return True
    return False
