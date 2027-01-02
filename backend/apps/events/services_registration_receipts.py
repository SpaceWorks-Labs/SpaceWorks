"""Keyed registration commands: retain the response without storing form answers.

Read lookup avoids repeating form/key preparation. The locked lookup and insert
share the event transaction, so concurrent retries cannot duplicate effects.
"""
from functools import wraps
from inspect import signature

from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext

from .models import Event, EventCommandReceipt, EventRegistration
from .programme.commands import ProgrammeConflict, fingerprint


def is_self_registration(function, values):
    return (function.__name__ == "register" and not values.get("staff_registration")
            and values.get("repair_duplicate"))


def operation_id(function, values):
    # Seat claims already have their own replay boundary. Only the public and
    # collaborative create routes add a receipt to the ordinary member path.
    if function.__name__ == "register" and not (values.get("staff_registration") or is_self_registration(function, values)):
        return None
    return values.get("operation_id") or (values.get("form_payload") or {}).get("operation_id")


def command_digest(function, values, *, legacy=False):
    payload = {key: (value.pk if hasattr(value, "_meta") else value)
               for key, value in values.items()
               if key not in {"actor", "event", "operation_id", "registration_form_intent"}}
    if payload.get("quote_digest") is None:
        payload.pop("quote_digest", None)  # Keep the digest of existing staff receipts.
    if payload.get("account_contact", True):
        payload.pop("account_contact", None)  # Same: only the exception is part of the command.
    if not legacy and is_self_registration(function, values):
        form = dict(payload.pop("form_payload") or {})
        answers = payload.pop("custom_answers")
        form.pop("operation_id", None)
        form.setdefault("answers", answers)
        if values.get("registration_form_intent") is not None:
            form = dict(values["registration_form_intent"])
            form.setdefault("answers", None)
        return fingerprint({"command": "register", "intent_version": 1, "payload": payload, "form": form})
    return fingerprint({"command": function.__name__, "payload": payload})


def matching_digest(function, values, digest):
    if digest in (command_digest(function, values), command_digest(function, values, legacy=True)):
        return True
    if not is_self_registration(function, values):
        return False
    # Older receipts hashed the serializer's storage shape. An ordinary answer
    # map can be recovered in either shape without dropping v2-only intent.
    form = values.get("form_payload")
    if form is None:
        form = {"operation_id": operation_id(function, values)}
        if values.get("custom_answers") is not None:
            form["answers"] = values["custom_answers"]
        former = {**values, "form_payload": form, "custom_answers": None}
    elif set(form) <= {"operation_id", "answers"}:
        former = {**values, "form_payload": None, "custom_answers": form.get("answers")}
    else:
        return False
    return digest == command_digest(function, former, legacy=True)


def find_receipt(function, values, event):
    operation, actor = operation_id(function, values), values.get("actor")
    if operation is None or actor is None:
        return None
    return EventCommandReceipt.objects.filter(event=event, actor=actor, operation_uuid=operation).first()


def require_replay_standing(event, values):
    from .hackathons.admission_bridge import require_ordinary_registration
    from .programme_locks import lock_admission_sources
    from .registration_access import require_registration_access
    from .services_registration_helpers import require_collaborative_locked
    from .website_visibility import public_q

    actor, member, via = values.get("actor"), values.get("member"), values.get("via_makerspace")
    if member is None or actor.pk != member.pk:
        raise Http404
    rows = Event.objects.filter(status=Event.Status.PUBLISHED, ends_at__gte=timezone.now())
    if not values.get("collaborative"):
        rows = rows.filter(public_q())
    fresh = get_object_or_404(rows.select_related("makerspace"), pk=event.pk, makerspace_id=event.makerspace_id)
    require_ordinary_registration(fresh)
    lock_admission_sources(fresh, [member.pk], extra_space_ids=[via.pk] if via else [])
    if values.get("collaborative"):
        require_collaborative_locked(fresh, actor, via)
    require_registration_access(fresh, actor, collaborative=values.get("collaborative", False), via=via)
    return fresh


def lookup(function, values, event):
    receipt = find_receipt(function, values, event)
    if receipt is None:
        return None
    reference = receipt.response_reference
    if not isinstance(reference, dict) or "registration_id" not in reference:
        raise ProgrammeConflict("idempotency_conflict", gettext("This operation ID was already used."))
    self_registration = is_self_registration(function, values)
    if self_registration != ("status" in reference):
        raise ProgrammeConflict("idempotency_conflict", gettext("This operation ID was already used."))
    if self_registration:
        event = require_replay_standing(event, values)
        result = get_object_or_404(EventRegistration, event=event, pk=reference["registration_id"],
                                   member=values["actor"])
        from .host_waivers import require_host_waiver
        from .organization_audience import AUDIENCE
        if event.registration_audience == AUDIENCE or values.get("collaborative"):
            require_host_waiver(event, values["actor"], registration=result, allow_consent=False)
    if not matching_digest(function, values, receipt.request_sha256):
        raise ProgrammeConflict("idempotency_conflict", gettext("This operation ID was already used."))
    if self_registration:
        result._registration_create_response = reference
        return result
    return get_object_or_404(EventRegistration, event=event, pk=reference["registration_id"])


def response_reference(result, *, self_registration):
    reference = {"registration_id": result.pk}
    if self_registration:
        reference["status"] = str(result.status)
        if getattr(result, "_already_registered", False):
            reference["already_registered"] = True
        snapshot = result.custom_answers
        if isinstance(snapshot, dict) and snapshot.get("version") == 2:
            from .contracts.subjects import AnswerSubject, SubjectKind
            from .programme.prepared_forms import intent_for
            reference["save_intent"] = intent_for(AnswerSubject(event_id=result.event_id, owner_member_id=result.member_id,
                kind=SubjectKind.REGISTRATION, subject_id=result.pk))
        result._registration_create_response = reference
    return reference


def holds_place(event, member):
    """Asked under the event lock: a repeated registration keeps the first answers, and the reply says so
    (api-contract-r2 F6)."""
    return member is not None and EventRegistration.objects.filter(event=event, member=member).exclude(
        status__in=(EventRegistration.Status.CANCELLED, EventRegistration.Status.REJECTED)).exists()


def registration_receipt(function):
    """Inside event_write: repeat lookup under locks and record in its rollback scope."""
    parameters = signature(function)

    @wraps(function)
    def wrapped(*args, **kwargs):
        bound = parameters.bind(*args, **kwargs)
        bound.apply_defaults()
        values = bound.arguments
        event = values["event"] if "event" in values else values["registration"].event
        replay = lookup(function, values, event)
        if replay is not None:
            return replay
        held = is_self_registration(function, values) and holds_place(event, values["member"])
        result = function(*args, **kwargs)
        if held:
            result._already_registered = True
        operation = operation_id(function, values)
        if operation is not None and values.get("actor") is not None:
            EventCommandReceipt.objects.create(event=event, actor=values["actor"], operation_uuid=operation,
                request_sha256=command_digest(function, values),
                response_reference=response_reference(result, self_registration=is_self_registration(function, values)))
        return result
    return wrapped
