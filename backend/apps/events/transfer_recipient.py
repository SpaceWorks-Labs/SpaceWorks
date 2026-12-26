"""What a ticket's new holder must satisfy and supply (decision 2196).

A transferred ticket carries nothing personal: the former holder's waiver acceptance, answers and
attendance reply are cleared (their consent stays in the audit trail), and the new holder accepts the
current waiver and answers the required questions before the transfer completes.
"""
from contextlib import contextmanager
from uuid import UUID

from django.conf import settings
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.audit.services import record

from .contracts.subjects import AnswerSubject, SubjectKind
from .orders_errors import OrderRefused
from .registration_access import has_active_event_membership

CONSENT_KEYS = ("host_waiver_id", "host_waiver_version", "host_waiver_accepted")
LIVE_OR_REFUSED = ("pending_approval", "registered", "waitlisted", "attended", "rejected")


def require_nothing_owed(row):
    """Decision 2246: the debt stays on the former holder, and a free crew place belongs to its crew member."""
    from apps.payments.models import Payment
    from .models import EventOrder
    if row.is_crew:
        raise OrderRefused("transfer_not_allowed", gettext("A crew place cannot be transferred."))
    subjects = (Payment.SubjectType.EVENT_REGISTRATION, Payment.SubjectType.EVENT_DEPOSIT)
    if (Payment.objects.filter(makerspace_id=row.event.makerspace_id, subject_type__in=subjects,
                               subject_id=row.pk, status=Payment.Status.PENDING).exists()
            or EventOrder.objects.filter(source_registration_id=row.pk, status=EventOrder.Status.PENDING).exists()):
        raise OrderRefused("payment_settlement_pending", gettext("Pay what is owed on this ticket before transferring it."))


def require_can_receive(row, member):
    """No second place, no rejected person, and a member-only ticket goes only to an active member."""
    event = row.event
    others = event.registrations.exclude(pk=row.pk)
    if others.filter(member=member, status__in=LIVE_OR_REFUSED).exists() or email_taken(event, member, exclude_pk=row.pk):
        raise OrderRefused("already_registered", gettext("You already have a place at this event."))
    if (row.ticket_type_id and row.ticket_type.audience == "member"
            and not has_active_event_membership(member, event.makerspace)):
        raise OrderRefused("transfer_not_allowed", gettext("This ticket is for members of the space only."))


def email_taken(event, member, *, exclude_pk=None):
    """Another live row at this event already uses the account's address, e.g. a guest staff added without an account."""
    from .services_registration_helpers import _existing_registration
    email = (member.email or "").strip().lower()
    generation = event_hash = None
    if settings.PII_ENCRYPTION_ENABLED:
        from apps.encryption.blind_index import active_generation, event_email_hash
        generation = active_generation()
        event_hash = event_email_hash(email, generation=generation.generation,
                                      makerspace_id=event.makerspace_id, event_id=event.pk)
    # Only a question, and the event is locked already: a row lock here would come before the account's lock
    # that `register` takes next (apps.core.lock_order).
    other = _existing_registration(event, None, email, generation, event_hash, lock=False)
    return bool(other and other.pk != exclude_pk and other.status != "cancelled")


def consent_and_answers(event, member, actor, values):
    """(waiver or None, canonical answers); refuses before anything on the row changes."""
    from .host_waivers import require_host_waiver
    from .services_registration_preparation import canonical_answers
    waiver = require_host_waiver(event, member, actor=actor,
                                 **{key: values[key] for key in CONSENT_KEYS if key in values})
    return waiver, canonical_answers(event, values.get("custom_answers"))


def clear_personal(row, *, actor):
    """Remove what belonged to the former holder alone. Returns the fields to save."""
    from .answer_derivations.models import EventAnswerDerivation
    from .models_participation import EventAttendanceReply
    sources = list(EventAnswerDerivation.objects.select_for_update().filter(registration=row))
    for source in sources:
        source.delete()
    replies, _ = EventAttendanceReply.objects.filter(registration=row).delete()
    record(actor, "event.ticket_personal_data_cleared", makerspace=row.event.makerspace, target=row,
           meta={"registration_id": row.pk, "answer_sources": len(sources), "attendance_replies": replies})
    row.host_waiver = row.host_waiver_accepted_at = row.host_waiver_version_accepted = None
    row.custom_answers, row.answer_locked_at, row.date_review_required = None, None, False
    return ["host_waiver", "host_waiver_accepted_at", "host_waiver_version_accepted", "custom_answers",
            "answer_locked_at", "date_review_required"]


def requirements(event, user):
    """What the accept screen must collect: the unaccepted host waiver and the event's questions."""
    from apps.makerspaces.models import MakerspaceMembership, MakerspaceWaiver
    from .hackathons.api_context import form_descriptor
    from .host_waivers import has_current_host_consent
    waiver = MakerspaceWaiver.objects.filter(makerspace_id=event.makerspace_id, is_active=True).first()
    membership = MakerspaceMembership.objects.filter(
        makerspace_id=event.makerspace_id, user=user, status="active").first()
    needed = waiver is not None and not has_current_host_consent(waiver, membership, None)
    return {"custom_form": form_descriptor(event, event.custom_form),
            "host_waiver": {"id": waiver.pk, "version": waiver.version, "body": waiver.body} if needed else None}


def claim_requirements(event, user):
    """A bought seat asks for what an ordinary signup would: `register` wants the host waiver only
    from a partner-organisation audience."""
    from .organization_audience import AUDIENCE
    data = requirements(event, user)
    if event.registration_audience != AUDIENCE:
        data["host_waiver"] = None
    return data


@contextmanager
def prepared_answers(event, member, values):
    """Prepare a v2 form for the person taking a place, outside the command's transaction.

    They hold no row yet (or the row still names the former holder), so the answers are a fresh subject.
    """
    schema = event.custom_form
    if not isinstance(schema, dict) or schema.get("schema_version") != 2:
        if values.get("form_payload"):
            raise ValidationError({"code": "invalid_form_input"})
        yield
        return
    from .programme.prepared_forms import owning_admission, prepare
    from .services_registration_preparation import _prepared
    payload = dict(values.get("form_payload") or {})
    payload.setdefault("answers", values.get("custom_answers"))
    try:
        operation = UUID(str(payload["operation_id"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise ValidationError({"code": "operation_required"}) from exc
    subject = AnswerSubject(event_id=event.pk, owner_member_id=member.pk,
                            kind=SubjectKind.REGISTRATION, creation_operation_id=operation)
    with owning_admission(actor=member, member=member):
        prepared = prepare(actor_id=member.pk, subject=subject, schema=schema, payload=payload)
    token = _prepared.set(prepared)
    try:
        yield
    finally:
        _prepared.reset(token)
