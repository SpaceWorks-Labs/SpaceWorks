"""Self-booking identity with optional community waiver obligations."""

from apps.hardware_requests.lending_privacy import refusals_about
from apps.makerspaces.models import MakerspaceMembership
from apps.presence.guard import MemberPresenceRequired, require_active_account, require_active_member


def require_booking_account(user, makerspace, *, paused_ok=False):
    if getattr(user, "is_tenant_dump_stub", False):
        raise MemberPresenceRequired()
    active = require_active_account(user, makerspace)
    # A membership is optional, but an existing revoked membership or outstanding
    # waiver must not be bypassed by the account-only branch.
    if MakerspaceMembership.objects.filter(user=user, makerspace=makerspace).exists():
        return require_active_member(user, makerspace, paused_ok=paused_ok)
    return active


def require_member_booked_for(actor, member, makerspace):
    """`require_active_member` for a member staff book for; `actor` hears a personal reason only as far as allowed."""
    with refusals_about(actor, makerspace.pk, member):
        return require_active_member(member, makerspace)
