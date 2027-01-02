"""The only writer of the event crew and of crew places (lane L21a, X44, #128 C-36).

A crew place is a registration flagged `is_crew`: free (no charge is ever raised), outside
capacity, never part of an order and never on a team. A person who already holds a
participant registration keeps it as it is; their crew role still shows on their badge.
Being on the crew grants NO event staff authority.
"""
from django.utils.translation import gettext
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.audit import services as audit
from apps.makerspaces.platform import feature_enabled

from apps.events.hackathons.admission_errors import fail
from apps.events.services_write_boundary import event_write
from .models_crew import ACTIVE_CREW_ASSIGNMENT_STATES, EventCrewMember

FEATURE = "events.crew"
KINDS_FEATURE = "events.crew_kinds"
LIVE_REGISTRATION = ("registered", "attended", "pending_approval", "waitlisted")


def require_feature(event):
    if not feature_enabled(event.makerspace, FEATURE):
        fail("not_found", gettext("Not found."), status=404)


def require_reach(event, actor):
    """Who may use an event's crew link: people with a tie to it, and anyone who could find it and register for it.

    The link holds a guessable event number, so everyone else gets the 404 a missing event gets. A person
    without a tie needs the event's page to be on the public list; an invite-only event needs their invitation
    instead, which is only read here and never used up. A person
    already on the crew keeps their own row (to read it or withdraw) whatever the audience becomes later.
    """
    from apps.events.member_standing import has_event_standing
    from apps.events.models import Event
    from apps.events.invites import holds_invitation
    from apps.events.registration_access import require_registration_access
    from apps.events.website_visibility import listed_q, public_q
    from apps.presence.guard import MemberPresenceRequired, WaiverAcceptanceRequired

    if has_event_standing(actor, event) or EventCrewMember.objects.filter(event=event, member=actor).exists():
        return
    try:
        by_invitation = event.registration_audience == "invite"
        if not Event.objects.filter(public_q() if by_invitation else listed_q(), pk=event.pk).exists() \
                or by_invitation and not holds_invitation(event, actor):
            raise Http404
        require_registration_access(event, actor)
    except (APIException, Http404, MemberPresenceRequired, WaiverAcceptanceRequired):
        fail("not_found", gettext("Not found."), status=404)


def kinds_enabled(event):
    return feature_enabled(event.makerspace, KINDS_FEATURE)


def check_kind(event, kind):
    """A kind may only be set while `events.crew_kinds` is on (off = the field is not accepted)."""
    if kind and not kinds_enabled(event):
        fail("crew_kinds_disabled", gettext("Crew kinds are not turned on for this space."), status=400)


def _open(event):
    if event.status != "published" or timezone.now() >= event.ends_at:
        fail("event_closed", gettext("This event no longer takes crew."))


def place_locked(event, crew, actor):
    """Give an approved crew member their free place, outside capacity and uncharged."""
    from apps.encryption.events_admission import outside_fence
    from apps.events.models import EventRegistration
    from apps.events.person_admission import shares_contact
    from apps.hardware_requests.lending_privacy import refusals_about
    from apps.makerspaces.minors_guard import require_minor_clearance

    member = crew.member
    existing = EventRegistration.objects.select_for_update().filter(event=event, member=member).first()
    if existing is not None and existing.status in LIVE_REGISTRATION:
        return None  # a participant keeps their own registration; it is not converted
    with outside_fence(), refusals_about(actor, getattr(event, "makerspace_id", None), member):
        require_minor_clearance(member, event.makerspace, "event")
    if existing is not None:
        # Rejoining reuses the canonical registration, whose unique crew link may
        # still belong to an ended role. Keep that role and its audit history,
        # but transfer the link under the same event/registration locks.
        previous = EventCrewMember.objects.select_for_update().filter(registration=existing).first()
        if previous is not None and previous.pk != crew.pk:
            if previous.state in ACTIVE_CREW_ASSIGNMENT_STATES or (previous.event_id, previous.member_id) != (event.pk, member.pk):
                fail("crew_exists", gettext("This person is already on the crew."))
            previous.registration = None
            previous.version += 1
            previous.save(update_fields=["registration", "version"])
            audit.record(actor, "event.crew.updated", makerspace=event.makerspace, target=previous,
                         meta={"event_id": event.pk, "crew_id": previous.pk, "fields": ["registration"]})
        row = existing  # one registration per email and event: reuse a cancelled or declined one
    else:
        row = EventRegistration(event=event, member=member, registered_via_makerspace=event.makerspace,
                                payment_via_makerspace=event.makerspace)
    row.name = member.display_name or member.username
    if shares_contact(event, member):  # otherwise a reused registration keeps the contact it was made with
        row.email, row.phone = member.email or "", member.phone or ""
    row.status, row.is_crew, row.quoted_amount, row.discount_amount = "registered", True, 0, 0
    row.ticket_type = row.promo_code = None
    row.cancelled_at, row.status_before_cancel = None, ""
    if existing is not None:
        row.version += 1
    row.save()
    from apps.events.services_calendar import calendar_registration_changed
    calendar_registration_changed(row)
    if existing is not None:
        from apps.events.attendance_confirmation import clear_for_new_place
        clear_for_new_place(row, actor=actor)
    crew.registration = row
    audit.record(actor, "event.crew.place_created", makerspace=event.makerspace, target=crew,
                 meta={"event_id": event.pk, "crew_id": crew.pk, "state": crew.state, "registration_id": row.pk})
    return row


def release_locked(crew, actor):
    from apps.events.services_registration_state import cancel_registration
    registration = crew.registration
    if registration is not None and registration.is_crew and registration.status == "registered":
        cancel_registration(registration, actor=None)
        audit.record(actor, "event.crew.place_released", makerspace=crew.event.makerspace, target=crew,
                     meta={"event_id": crew.event_id, "crew_id": crew.pk, "state": crew.state,
                           "registration_id": registration.pk})


@event_write
def signup(event, *, actor, crew_role="", answers="{}", dietary="", show_publicly=False):
    from apps.events.hackathons.admission_transactions import require_member
    from apps.events.models_participation import EventParticipationSettings
    require_feature(event)
    require_member(actor)
    require_reach(event, actor)
    settings = EventParticipationSettings.for_event(event)
    if not settings.crew_signup_open:
        fail("not_found", gettext("Not found."), status=404)
    _open(event)
    from .volunteer_eligibility import require_volunteer_eligibility  # decision 977: Who can volunteer
    require_volunteer_eligibility(actor, event.makerspace)
    if EventCrewMember.objects.filter(event=event, member=actor, state__in=ACTIVE_CREW_ASSIGNMENT_STATES).exists():
        fail("crew_exists", gettext("You already signed up for this crew."))
    crew = EventCrewMember.objects.create(makerspace=event.makerspace, event=event, member=actor, crew_role=crew_role,
                                          answers=answers, dietary=dietary, show_publicly=show_publicly)
    audit.record(actor, "event.crew.signed_up", makerspace=event.makerspace, target=crew,
                 meta={"event_id": event.pk, "crew_id": crew.pk, "state": crew.state})
    if not settings.crew_approval_required:
        _approve_locked(event, crew, actor, reason="auto_approved")
    return crew


def _approve_locked(event, crew, actor, *, reason):
    crew.state, crew.decided_by, crew.decided_at = "approved", actor, timezone.now()
    crew.version += 1
    place_locked(event, crew, actor)
    crew.save()
    audit.record(actor, "event.crew.approved", makerspace=event.makerspace, target=crew,
                 meta={"event_id": event.pk, "crew_id": crew.pk, "state": crew.state, "reason_code": reason})


@event_write(permission="manage_volunteers")
def add(event, *, actor, member, crew_role="", kind=None):
    require_feature(event)
    check_kind(event, kind)
    _open(event)
    if EventCrewMember.objects.filter(event=event, member=member, state__in=ACTIVE_CREW_ASSIGNMENT_STATES).exists():
        fail("crew_exists", gettext("This person is already on the crew."))
    crew = EventCrewMember.objects.create(makerspace=event.makerspace, event=event, member=member,
                                          origin=EventCrewMember.Origin.STAFF, crew_role=crew_role, kind=kind or None)
    _approve_locked(event, crew, actor, reason="added_by_staff")
    from apps.events.notices_r2_l21a import crew_notice
    crew_notice(crew, "crew_invited")
    return crew


@event_write(permission="manage_volunteers")
def decide(event, *, actor, crew_id, approve, expected_version):
    require_feature(event)
    crew = get_object_or_404(EventCrewMember.objects.select_for_update(), pk=crew_id, event=event)
    if crew.version != expected_version:
        fail("stale_version", gettext("This crew row changed. Refresh it."), version=crew.version)
    if crew.state != "applied":
        fail("invalid_transition", gettext("Only a pending sign-up can be decided."))
    if approve:
        _open(event)
        _approve_locked(event, crew, actor, reason="reviewed")
    else:
        crew.state, crew.decided_by, crew.decided_at = "declined", actor, timezone.now()
        crew.version += 1
        crew.save()
        audit.record(actor, "event.crew.declined", makerspace=event.makerspace, target=crew,
                     meta={"event_id": event.pk, "crew_id": crew.pk, "state": crew.state})
    from apps.events.notices_r2_l21a import crew_notice
    crew_notice(crew, "crew_decided")
    return crew


@event_write
def end(event, *, actor, crew_id, own):
    """A member withdraws their own crew role, or staff remove someone; the free place goes."""
    from apps.events import event_authority
    require_feature(event)
    # No select_related here: FOR UPDATE cannot cover the nullable side of the registration join.
    crew = get_object_or_404(EventCrewMember.objects.select_for_update(), pk=crew_id, event=event)
    if own and crew.member_id != actor.pk:
        fail("not_found", gettext("Not found."), status=404)
    if not own:
        event_authority.require(actor, event, "manage_volunteers")
    if crew.state not in ACTIVE_CREW_ASSIGNMENT_STATES:
        fail("invalid_transition", gettext("This crew role has already ended."))
    crew.state = "withdrawn" if own else "removed"
    crew.version += 1
    release_locked(crew, actor)
    crew.save()
    if own:
        audit.record(actor, "event.crew.withdrawn", makerspace=event.makerspace, target=crew,
                     meta={"event_id": event.pk, "crew_id": crew.pk, "state": crew.state})
    else:
        audit.record(actor, "event.crew.removed", makerspace=event.makerspace, target=crew,
                     meta={"event_id": event.pk, "crew_id": crew.pk, "state": crew.state})
    return crew


@event_write(permission="manage_volunteers")
def update(event, *, actor, crew_id, expected_version, **changes):
    """Staff edit a crew row: its label, its kind, and whether the public section shows it."""
    require_feature(event)
    crew = get_object_or_404(EventCrewMember.objects.select_for_update(), pk=crew_id, event=event)
    if crew.version != expected_version:
        fail("stale_version", gettext("This crew row changed. Refresh it."), version=crew.version)
    if crew.state not in ACTIVE_CREW_ASSIGNMENT_STATES:
        fail("invalid_transition", gettext("This crew role has already ended."))
    if "kind" in changes:
        check_kind(event, changes["kind"])
    for key in ("crew_role", "kind", "staff_hidden"):
        if key in changes:
            setattr(crew, key, (changes[key] or None) if key == "kind" else changes[key])
    crew.version += 1
    crew.save()
    audit.record(actor, "event.crew.updated", makerspace=event.makerspace, target=crew,
                 meta={"event_id": event.pk, "crew_id": crew.pk, "fields": sorted(changes)})
    return crew


@event_write(permission="manage_volunteers")
def reorder(event, *, actor, ids):
    """Set the staff order of the crew: `ids` lists each crew member of this event once."""
    require_feature(event)
    rows = {row.pk: row for row in EventCrewMember.objects.select_for_update().filter(event=event, pk__in=ids)}
    if len(set(ids)) != len(ids) or len(rows) != len(ids):
        fail("invalid_order", gettext("List each crew member of this event once."), status=400)
    for position, crew_id in enumerate(ids, start=1):
        if rows[crew_id].position != position:
            rows[crew_id].position = position
            rows[crew_id].save(update_fields=["position"])
    audit.record(actor, "event.crew.reordered", makerspace=event.makerspace, target=event,
                 meta={"event_id": event.pk, "count": len(ids)})
