from django.utils.translation import gettext
import hashlib
import json
from django.shortcuts import get_object_or_404

from apps.events import unit_scope
from apps.events.credentials.boundary import advance, event_command, require_version
from apps.events.credentials.errors import ProgrammeConflict
from apps.events.credentials.models import EventCredentialCommand
from apps.events.models_certificates import EventAttendanceCertificate
from .issuance import create_for_subject_locked
from .lifecycle import revoke_locked
from .locked import certificate_preparation


def change_certificate(event_id, certificate_id, *, actor, action, operation_id, expected_version, reason):
    from apps.events import event_authority
    from apps.events.services_preflight import fresh_actor
    actor = fresh_actor(actor)
    event_authority.get_event(actor, event_id, None)
    digest = hashlib.sha256(json.dumps(["certificate", action, certificate_id, expected_version, reason]).encode()).hexdigest()
    identity = get_object_or_404(EventAttendanceCertificate.objects.select_related("event"),
                                 pk=certificate_id, event_id=event_id)
    unit_scope.require(actor, identity.event.makerspace_id, identity.recipient_member_id)
    prepared = certificate_preparation(identity, for_issue=action == "reissue", actor=actor)
    with event_command(event_id, actor=actor, account_ids=prepared.account_ids,
                       revalidate=prepared.revalidate, command="certificates.commands.change_certificate") as (event, actor):
        receipt = EventCredentialCommand.objects.filter(event=event, operation_id=operation_id).first()
        if receipt:
            if receipt.actor_id != actor.pk or receipt.request_sha256 != digest:
                raise ProgrammeConflict(gettext("Operation ID was already used."), code="operation_conflict")
            return receipt.result
        require_version(event, expected_version)
        row = get_object_or_404(EventAttendanceCertificate.objects.select_for_update(), pk=certificate_id, event=event)
        if action == "revoke":
            row = revoke_locked(event, row, actor=actor, reason=reason)
        elif action == "reissue":
            if row.status != "revoked":
                raise ProgrammeConflict(gettext("Revoke the earlier certificate before reissuing."))
            row = create_for_subject_locked(event, subject_kind="registration" if row.registration_id else "role_assignment",
                subject_id=row.registration_id or row.role_assignment_id, kind=row.kind, actor=actor,
                award_id=row.award_id, result_revision_id=row.result_revision_id, prepared=prepared)
        else:
            raise ValueError("Unknown certificate action.")
        result = {"id": row.pk, "event_id": event.pk, "version": advance(event),
                  "state": "applied", "allowed_actions": []}
        EventCredentialCommand.objects.create(event=event, operation_id=operation_id, actor=actor,
                                             request_sha256=digest, result=result)
        return result
