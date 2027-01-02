"""Audience checks shared by every registration caller."""

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.makerspaces.models import MakerspaceMembership
from apps.presence.guard import require_active_account, require_active_member, MemberPresenceRequired
from apps.makerspaces.constants import MEMBER_ACCOUNTS_MODULE


def validate_event_audience(event):
    from rest_framework.exceptions import NotFound
    from .models_categories import EventCategory
    category_id = getattr(event, "category_id", None)
    if category_id and not EventCategory.objects.filter(pk=category_id, makerspace=event.makerspace).exists():
        raise NotFound(gettext("Category not found."))
    key = {"accounts": "events.account_registration", "invite": "events.invites", "participating_organizations": "events.organization_audience"}.get(event.registration_audience)
    if key and not feature_enabled(event.makerspace, key):
        raise ValidationError({"registration_audience": [gettext("Enable this event audience feature first.")]})


def effective_default_audience(makerspace):
    """Decision 2150: without the membership module a `members` space default reads as `accounts`.

    Only while account registration is on: with it off no audience works by default, so a draft
    keeps the stored default and publish refuses it with `audience_requires_membership` as before.
    """
    audience = makerspace.event_default_registration_audience
    if audience == "members" and not module_enabled(makerspace, "membership") \
            and feature_enabled(makerspace, "events.account_registration"):
        return "accounts"
    return audience


def refuse_members_audience(makerspace, audience, previous=None):
    """Decision 2150: a members-only audience is refused on save while the membership module is off.

    `previous` is the audience the row already holds, so an untouched legacy row still saves.
    """
    from .audience_default import CODE
    if audience == "members" and previous != "members" and not module_enabled(makerspace, "membership"):
        raise ValidationError({"registration_audience": [gettext(
            "Membership is off in this space, so nobody can register as a member. Choose another audience.")],
            "code": CODE})


def require_registration_access(event, member, *, staff=False, collaborative=False, via=None):
    from .organization_audience import require_organization_audience
    require_organization_audience(event, member)
    # Keep the trusted legacy service seam for old imports/tests using contact-only
    # registrations. HTTP callers always supply an identified account.
    if member is None:
        if event.registration_audience != "members":
            raise MemberPresenceRequired()
        return
    validate_event_audience(event)
    if not staff:  # decision 977: the space's Who-can-use rule for events, default and per-event override
        from apps.groupings.eligibility import require as require_eligible
        require_eligible(member, event.makerspace, "event", f"event:{event.pk}", {
            "starts_at": getattr(event, "starts_at", None), "purpose": "event",
            "invited": event.registration_audience == "invite"})
    from apps.encryption.events_admission import outside_fence
    from apps.makerspaces.minors_guard import require_minor_clearance  # decision 223 (k)
    with outside_fence():  # the audience gate precedes any events admission; the profile is not an events row
        require_minor_clearance(member, event.makerspace, "event")  # the host space decides
    if collaborative:
        require_active_member(member, via or event.makerspace)
    elif event.registration_audience == "members":
        if not (module_enabled(event.makerspace, "membership")
                and module_enabled(event.makerspace, MEMBER_ACCOUNTS_MODULE)):
            raise MemberPresenceRequired()
        if staff:
            require_active_account(member, event.makerspace)
            if not MakerspaceMembership.objects.filter(user=member, makerspace=event.makerspace, status="active").exists():
                raise MemberPresenceRequired()
        else:
            require_active_member(member, event.makerspace)
    else:
        require_active_account(member, event.makerspace)


def require_staff_registration_access(event, member, actor, **kwargs):
    """`require_registration_access` for somebody `actor` registers: they hear a personal reason only as far as allowed."""
    from apps.hardware_requests.lending_privacy import refusals_about
    with refusals_about(actor, event.makerspace_id, member):
        require_registration_access(event, member, staff=True, **kwargs)


def require_confirmable(event, member, *, actor):
    """What an applicant needs when `actor` confirms their place, told to `actor` the same way."""
    from .hackathons.admission_transactions import require_member
    from apps.hardware_requests.lending_privacy import refusals_about
    with refusals_about(actor, event.makerspace_id, member):
        require_member(member)
        require_registration_access(event, member)


def has_active_event_membership(user, makerspace):
    return bool(
        module_enabled(makerspace, "membership")
        and user and user.is_authenticated and user.is_active
        and user.access_status == "active"
        and MakerspaceMembership.objects.filter(user=user, makerspace=makerspace, status="active").exists()
    )
