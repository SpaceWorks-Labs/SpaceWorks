"""Ordinary v2 forms prepare F/P state before the registration transaction."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from functools import wraps
from inspect import signature
from uuid import UUID

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from .contracts.subjects import AnswerSubject, SubjectKind
from .models import EventRegistration
from .orders_context import current_seat

OWN_EDIT = "edit_own_registration_answers"
EDITS = ("edit_registration_answers", OWN_EDIT)
_prepared = ContextVar("ordinary_registration_form", default=None)


def ordinary_form(function):
    parameters = signature(function)
    @wraps(function)
    def wrapped(*args, **kwargs):
        bound = parameters.bind(*args, **kwargs)
        bound.apply_defaults()
        values = bound.arguments
        # The member-account boundary comes first: a staff or platform account is refused
        # before any form preparation reads the event (account split M5).
        if values.get("member") is not None:
            from apps.accounts.account_kind_guards import require_member_account
            require_member_account(values["member"])
        target = values.get("event") or values.get("registration").event
        from .services_preflight import preflight
        permission = False if function.__name__ in ("register", OWN_EDIT) else "manage_registrations"
        preflight(function, values, target, permission)
        from apps.events.services_capabilities import admit_capabilities
        def revalidate(fresh):
            preflight(function, values, fresh, permission)
        admit_capabilities(target, "services_registration_preparation.wrapped", context=values, revalidate=revalidate)
        from .services_registration_receipts import find_receipt, lookup
        if find_receipt(function, values, target) is not None:
            # Repeat the complete locked admission without provisioning keys or
            # preparing forms. A receipt never bypasses a newly closed fence.
            from .services_write_boundary import write_boundary
            member, via = values.get("member"), values.get("via_makerspace")
            host = target.makerspace_id
            with write_boundary(target, lock_only_tenants=(),
                pii_tenants=(host, via.pk) if via else (host,), write_tenants=(host,),
                actor=values.get("actor"),
                account_ids=(member.pk,) if member else (),
                command="services_registration_preparation.wrapped",
                capability_context=values, revalidate=revalidate, prepare_private=False):
                return lookup(function, values, target)
        if current_seat() is not None and _prepared.get() is not None:
            return function(*args, **kwargs)  # the seat claim prepared its answers before its transaction
        schema = target.custom_form
        if not isinstance(schema, dict) or schema.get("schema_version") != 2:
            if values.get("form_payload"):
                raise ValidationError({"code": "invalid_form_input"})
            return function(*args, **kwargs)
        member = values.get("member") or getattr(values.get("registration"), "member", None)
        if member is None:
            raise ValidationError({"code": "member_required"})
        existing = values.get("registration") or EventRegistration.objects.filter(event=target, member=member).order_by("-created_at", "-pk").first()
        if (values.get("repair_duplicate") and existing and existing.status in
                ("registered", "waitlisted", "pending_approval")):
            return function(*args, **kwargs)
        payload = dict(values.get("form_payload") or {})
        if "custom_answers" in payload and "answers" in payload:
            raise ValidationError({"code": "answer_field_conflict"})
        if "answers" not in payload:
            payload["answers"] = values.get("custom_answers")
            if payload["answers"] is None and function.__name__ in EDITS:
                payload["answers"] = {}  # nothing is sent, so nothing changes
        try:
            operation = UUID(str(payload["operation_id"]))
        except (ValueError, KeyError, TypeError) as exc:
            raise ValidationError({"code": "operation_required", "detail": gettext(
                "The questions of this event changed. Load the page again and check the answers.")}) from exc
        actor = values.get("actor")
        if not isinstance(payload.get("save_choices", {}), dict) or not isinstance(payload.get("derivations", {}), dict):
            raise ValidationError({"code": "invalid_form_input"})
        if any(not isinstance(item, dict) for item in payload.get("derivations", {}).values()):
            raise ValidationError({"code": "invalid_form_input"})
        if actor and actor.pk != member.pk:
            # Private source derivation/owner review and vault consent belong
            # to the member, even when staff may edit ordinary raw event answers.
            if any(payload.get("save_choices", {}).values()) or payload.get("derivations"):
                raise ValidationError({"code": "owner_consent_required"})
            if function.__name__ in EDITS:
                refuse_birth_guess(existing, target, payload, actor)
        subject = AnswerSubject(event_id=target.pk, owner_member_id=member.pk,
            kind=SubjectKind.REGISTRATION, **({"subject_id": existing.pk} if existing else {"creation_operation_id": operation}))
        from .answer_disclosure import hidden_answers
        from .programme.prepared_forms import owning_admission, prepare
        base, edit, unseen = {}, {}, set()
        if function.__name__ in EDITS:
            # Only the answers sent change; the rest, and a private birth date, stay as stored (api-contract-r2 F3).
            def stored():
                row = EventRegistration.objects.get(pk=existing.pk, event=target)
                base["base_version"] = row.version
                if function.__name__ != OWN_EDIT:
                    unseen.update(hidden_answers(target, row.custom_answers) - set(payload["answers"]))
                return row.custom_answers or {}
            edit = {"previous_answers": stored, "keep_ages": True, "uncompared": unseen}
        with owning_admission(revalidate=revalidate, **values):
            prepared = prepare(actor_id=member.pk, subject=subject, schema=schema, payload=payload, **edit)
        if base:
            prepared = replace(prepared, **base)
        token = _prepared.set(prepared)
        try:
            return function(*args, **kwargs)
        finally:
            _prepared.reset(token)
    from apps.encryption.events_admission import strict_entry
    return strict_entry(wrapped)


def refuse_birth_guess(registration, event, payload, actor):
    """A right and a wrong guess of a birth date staff do not see get this same refusal, before anything is read."""
    from .answer_disclosure import hidden_births
    from .services_core import _audit
    answers = payload["answers"]
    if isinstance(answers, dict) and set(answers) & hidden_births(event, registration.custom_answers):
        _audit(event, actor, "event.registration.birth_date_refused", registration)
        raise ValidationError({"code": "owner_consent_required", "detail": gettext(
            "Only the member can enter or change this birth date.")})


def canonical_answers(event, raw):
    from apps.forms_schema.validation import validate_answers
    if not isinstance(event.custom_form, dict) or event.custom_form.get("schema_version") != 2:
        return validate_answers(event.custom_form, raw)
    from .registration_form_adapter import require_private_registration_answers
    from .programme.prepared_forms import require_current
    require_private_registration_answers()
    prepared = _prepared.get()
    if prepared is None:
        raise ValidationError({"code": "form_preparation_required"})
    require_current(prepared, event, event.custom_form)
    return prepared.snapshot


def require_same_answers(registration):
    """An edit was merged with the answers read before the lock; refuse it when they moved since."""
    prepared = _prepared.get()
    if prepared is not None and prepared.base_version not in (None, registration.version):
        from .programme.commands import ProgrammeConflict
        raise ProgrammeConflict("answers_changed", gettext(
            "This registration changed while you were editing. Load it again and check the answers."))


def attach_answers(event, registration):
    prepared = _prepared.get()
    if prepared is None:
        return
    from .programme.prepared_forms import apply_locked, require_current
    from .programme_locks import current_locks
    require_current(prepared, event, event.custom_form)
    subject = AnswerSubject(event_id=event.pk, owner_member_id=registration.member_id,
        kind=SubjectKind.REGISTRATION, subject_id=registration.pk)
    apply_locked(prepared, subject=subject, locks=current_locks(event.pk))
    issue_ordinary_credential_locked(event, registration, actor=registration.member)


def issue_ordinary_credential_locked(event, registration, *, actor=None):
    snapshot = registration.custom_answers
    if not isinstance(snapshot, dict) or snapshot.get("version") != 2:
        return
    if registration.status in ("registered", "attended"):
        from .credentials.workflow import issue_locked
        from .credentials.preparation import prepared_issue
        issue_locked(event, registration, actor=actor,
                     prepared=prepared_issue(event.pk, registration.pk))
    elif registration.credential_mode != "inert":
        registration.credential_mode = "inert"
        registration.save(update_fields=["credential_mode"])
