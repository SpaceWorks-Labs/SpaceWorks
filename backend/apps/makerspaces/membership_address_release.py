"""Free an address that another account's open request still carries after that account moved away from it."""
from apps.audit import services as audit
from apps.makerspaces.models import MembershipRequest
from apps.makerspaces.models_roles import OPEN_REQUEST_STATES


def release_moved_address(actor, makerspace, email, applicant):
    """Caller holds the makerspace lock and is about to insert a request carrying `email`. A linked row whose
    account no longer has that address stays open for its owner, but stops claiming the address."""
    if not email:
        return
    rows = MembershipRequest.objects.select_for_update().filter(
        makerspace=makerspace, state__in=OPEN_REQUEST_STATES, invite_email=email, user__isnull=False,
    )
    if applicant is not None:
        rows = rows.exclude(user=applicant)
    for row in rows:
        if (row.user.email or "").strip().lower() == email:
            continue
        row.invite_email = ""
        row.save(update_fields=["invite_email", "updated_at"])
        # No address in the entry: it says nothing about the other account to whoever reads the log.
        audit.record(actor, "membership.request_address_released", makerspace=makerspace, target=row)
