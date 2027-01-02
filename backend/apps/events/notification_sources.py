"""Live source checks for every events envelope (send, retry, deferred release, digest).

The shared layer adds account standing, tenant servability, staff scope, channel gates,
preferences and endpoint consent. These checks add what only events knows: the event still
exists with its module on, the recipient still owns the registration, a delegate still holds
the grant, a campaign is still live with its original sender's authority.
"""

from apps.integrations.notification_sources import NotificationSource, register_source
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.servability import is_servable


def _event(envelope):
    from .models import Event
    event = Event.objects.select_related("makerspace").filter(pk=envelope.context.get("event_id")).first()
    return event if (event is not None and is_servable(event.makerspace)
                     and module_enabled(event.makerspace, "events")) else None


def deliver_addressed(envelope, send):
    """Fresh admission for an outbox worker, including eager delivery after commit."""
    from apps.encryption.events_admission import current_grant, strict_scope
    from apps.encryption.preparation import fresh_preparation
    from apps.integrations.notification_sources import source_eligible
    from apps.tenant_rls.context import capability_context, tenant_context
    from .notice_admission import run_admitted
    from .runtime_admission import declare_private_scope

    # A collaborator's envelope is stored in its destination tenant. Only
    # metadata discovery uses the fan-out capability, then both scopes are named.
    with capability_context("notification_fanout", label="events.addressed_notice"):
        event = _event(envelope)
    if event is None:
        # The space or its events module is gone or closed: end the waiting legs, as below.
        with tenant_context({envelope.makerspace_id}, label="events.addressed_notice"):
            return _drop(envelope)
    tenant_ids = {event.makerspace_id, envelope.makerspace_id}

    admitted = []

    def deliver():
        admitted.append(True)
        if not source_eligible(envelope):
            return _drop(envelope)
        grant = current_grant()
        declare_private_scope(grant.events, grant.tenants | tenant_ids, grant.accounts)
        return send()

    with (tenant_context(tenant_ids, label="events.addressed_notice"),
          strict_scope(fresh=True), fresh_preparation()):
        run_admitted(event, deliver)
        if not admitted:  # the event, its space or the module is gone: nothing may be sent
            _drop(envelope)


def _drop(envelope):
    """A notice that may no longer be sent ends its waiting legs too, not only itself."""
    from django.db.models import Q
    from apps.integrations.notification_delivery_claim import finish_skipped
    from apps.integrations.notification_outbox import mark_processed

    waiting = envelope.deliveries.filter(Q(state="retrying") | Q(state="failed", retryable=True), claim_until=None)
    for pk in list(waiting.values_list("pk", flat=True)):
        finish_skipped(pk, "live_eligibility_changed", keep_held=True)
    mark_processed(envelope)


def _current_lifecycle(envelope, event):
    from .models import EventRegistration
    from .notification_envelopes import lifecycle_revision
    context = envelope.context
    expected_event = {
        "published": "published", "cancelled": "cancelled", "completed": "completed",
        "series_published": "published", "series_cancelled": "cancelled", "series_completed": "completed",
    }.get(envelope.event)
    if (context.get("notice") != envelope.event
            or context.get("event_status") != event.status
            or (expected_event and event.status != expected_event)):
        return False, None
    registration_id = envelope.context.get("registration_id")
    if not registration_id:
        return (envelope.source_id == f"e{event.pk}"
                and envelope.revision == lifecycle_revision(event, None)), None
    registration = EventRegistration.objects.filter(pk=registration_id, event=event).first()
    valid = bool(registration and envelope.source_id == f"r{registration.pk}"
                 and envelope.revision == lifecycle_revision(event, registration))
    return valid, registration


def _owner_space(registration):
    return registration.registered_via_makerspace_id or registration.event.makerspace_id


def lifecycle_eligible(envelope):
    from .notification_envelopes import _owner_allowed
    event = _event(envelope)
    if event is None:
        return False
    current, registration = _current_lifecycle(envelope, event)
    if not current:
        return False
    if envelope.audience == "staff":
        if envelope.makerspace_id == event.makerspace_id:
            return True
        # Organizer spaces: the organization link and its kill switch are re-read live.
        from .notifications import _organizer_spaces
        return _organizer_spaces(event.pk, event.makerspace_id).filter(makerspace_id=envelope.makerspace_id).exists()
    return bool(envelope.audience == "requester" and registration
                and envelope.makerspace_id == _owner_space(registration)
                and registration.member_id == envelope.recipient_id
                and _owner_allowed(envelope.makerspace, envelope.event))


def grant_eligible(envelope):
    from .grant_recipients import holds_registration_grant
    event = _event(envelope)
    return bool(event and envelope.audience == "member" and _current_lifecycle(envelope, event)[0]
                and envelope.makerspace_id == event.makerspace_id
                and holds_registration_grant(envelope.recipient_id, event))


def reminder_eligible(envelope):
    from django.utils import timezone
    from .models import Event, EventRegistration
    from .notification_envelopes import _owner_allowed
    from apps.makerspaces.reminder_policy import reminder_offsets
    from apps.operations.reminder_types import superseded
    event = _event(envelope)
    if event is None or event.status != Event.Status.PUBLISHED or event.starts_at <= timezone.now():
        return False
    if event.starts_at.isoformat() != envelope.context.get("starts_at"):
        return False  # rescheduled: the new start gets its own reminder
    if envelope.audience != "requester" or not _owner_allowed(envelope.makerspace, envelope.event):
        return False
    if (type(envelope.context.get("offset_seconds")) is not int
            or envelope.context["offset_seconds"] not in reminder_offsets(envelope.makerspace, "event")):
        return False
    if superseded(envelope.context["offset_seconds"],  # held over the quiet hours: one mail
                  reminder_offsets(envelope.makerspace, "event"), event.starts_at, timezone.now()):
        return False
    row = EventRegistration.objects.filter(
        pk=envelope.source_id, event=event, member_id=envelope.recipient_id,
        status=EventRegistration.Status.REGISTERED).first()
    from .reminders import fresh_signup
    return bool(row and row.pk == envelope.context.get("registration_id")
                and not fresh_signup(row, envelope.context["offset_seconds"],
                                     getattr(envelope, "created_at", None) or timezone.now())
                and _owner_space(row) == envelope.makerspace_id)


def broadcast_eligible(envelope):
    from .broadcast_channels import personal_source_eligible
    return personal_source_eligible(envelope)


def certificate_eligible(envelope):
    # Programme certificates carry their own subject; the account split still requires
    # a requester audience, the certificate row named by the source, and the owner space.
    from .certificates.notifications import eligible
    if envelope.audience != "requester" or str(envelope.source_id) != str(envelope.context.get("certificate_id")):
        return False
    if not eligible(envelope):
        return False
    from .models import EventAttendanceCertificate
    row = EventAttendanceCertificate.objects.select_related("event", "registration").filter(
        pk=envelope.context.get("certificate_id")).first()
    owner = (row.registration.registered_via_makerspace_id if row.registration_id else None) or row.event.makerspace_id
    return owner == envelope.makerspace_id


SOURCES = {
    "events.lifecycle": NotificationSource(lifecycle_eligible),
    "events.grant_staff": NotificationSource(grant_eligible),
    "events.reminder": NotificationSource(reminder_eligible),
    "events.broadcast": NotificationSource(broadcast_eligible),
    "events.certificate": NotificationSource(certificate_eligible),
}


def register_event_sources():
    for kind, source in SOURCES.items():
        register_source(kind, source)
    # Release 2 L2: deferred removal notice, ticket re-send, approval digest, mentor alerts.
    from .approval_digest import SOURCE as DIGEST_SOURCE, digest_eligible
    from .notices_r2_l2 import REMOVAL_SOURCE, TICKET_SOURCE, connect, removal_eligible, ticket_eligible
    register_source(REMOVAL_SOURCE, NotificationSource(removal_eligible))
    register_source(TICKET_SOURCE, NotificationSource(ticket_eligible))
    register_source(DIGEST_SOURCE, NotificationSource(digest_eligible))
    connect()
    # Staged forms: assignment notices, incomplete-form warnings, milestones and RSVP deadlines.
    from .staged_forms.milestone_notices import MILESTONE_NOTICE_SOURCE
    from .staged_forms.notices import NOTICE_SOURCE, WARNING_NOTICE_SOURCE
    from .staged_forms.rsvp_reminders import RSVP_NOTICE_SOURCE
    register_source("event.stage_form", NOTICE_SOURCE)
    register_source("event.stage_warning", WARNING_NOTICE_SOURCE)
    register_source("event.stage_milestone", MILESTONE_NOTICE_SOURCE)
    register_source("events.rsvp_deadline", RSVP_NOTICE_SOURCE)
    # Release 2 L6: ticket orders (confirmation, reminders, type changes, pass occurrences, venue fees).
    from .notices_r2_l6 import register as register_order_notices
    register_order_notices()
    # screens-05-r2 F3: an accepted ticket offer tells the person who sent it.
    from .notices_transfer import register as register_transfer_notices
    register_transfer_notices()
    # Parity E-B5: the 24-hour pay window opening and running out.
    from .notices_pay_window import register as register_pay_window_notices
    register_pay_window_notices()
    # Release 2 L21a: stage advances, attendance confirmation and crew decisions.
    from .notices_r2_l21a import register as register_participation_notices
    register_participation_notices()
    # Release 2 L21b: a recorded prize payout tells its winner.
    from .judging.payout_notices import register as register_payout_notices
    register_payout_notices()
    # Decision 301: the prize steps that told nobody (split proposed, details verified, forfeited, recovery opened).
    from .judging.prize_notices import register as register_prize_step_notices
    register_prize_step_notices()
    # Decision 628: opening the feedback survey tells the attendees.
    from .feedback_notices import register as register_feedback_notices
    register_feedback_notices()
    # persona-fx-events F13: collaboration invite, answer, leave and removal tell the other space's managers.
    from .collaboration_notices import register as register_collaboration_notices
    register_collaboration_notices()
    # r2-idcards-best C4: a signatory is asked to approve a certificate design that prints them.
    from .certificates.signatory_notifications import SOURCE as SIGNATURE_SOURCE, eligible as signature_eligible
    register_source(SIGNATURE_SOURCE, NotificationSource(signature_eligible))
    # A finished certificate batch that left people out tells its issuer.
    from .certificates.batch_notices import SOURCE as BATCH_SOURCE, eligible as batch_eligible
    register_source(BATCH_SOURCE, NotificationSource(batch_eligible))
    # Decision 216: linked event/booking/loan change notices (review prompts; nothing is moved).
    from .linked_booking_notices import register as register_linked_booking
    from .linked_change_notices import register as register_linked_changes
    register_linked_booking()
    register_linked_changes()
    from .linked_outage_notices import register as register_linked_outages
    register_linked_outages()
