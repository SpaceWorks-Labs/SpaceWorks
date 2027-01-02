from apps.events.services_preflight import fresh_actor
from django.utils.translation import gettext
import hashlib
import json

from django.utils import timezone
from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit.services import record
from apps.makerspaces.member_unit_scope import is_narrowed, require_space_wide
from apps.events import unit_scope
from apps.events.credentials.boundary import advance, event_command, require_version
from apps.events.credentials.errors import ProgrammeConflict
from . import batch_notices, item_failures
from .issuance import create_for_subject_locked
from .models import CertificateIssueBatch, CertificateIssueBatchItem, EventCertificatePublicationPolicy
from .subjects import require_subject
from .preparation import prepare_issuance

MAX_BATCH = 10_000
CHUNK_SIZE = 100


def preview(event, *, actor, subjects):
    from apps.events import event_authority
    event_authority.require(actor, event, None)
    eligible = []
    from apps.events.services_capabilities import admit_capabilities
    admit_capabilities(event, "certificates.batches.preview", actor=actor,
        revalidate=lambda fresh: event_authority.require(fresh_actor(actor), fresh, None))
    prepared = prepare_issuance(event.pk, subjects, for_issue=False, actor=actor)
    with event_command(event.pk, actor=actor, account_ids=prepared.account_ids,
                       revalidate=prepared.revalidate, command="certificates.batches.preview") as (event, _actor):
        _require_unit(actor, event, prepared, subjects)
        for item in subjects:
            require_subject(event, **item, actor=actor,
                            prepared=prepared.recipient(item["subject_kind"], item["subject_id"]))
            eligible.append(item)
    return {"eligible_count": len(eligible), "event_version": event.version,
            "public_verification_disclosure": "Verification publishes the event title, date and valid or revoked status only."}


def enqueue(event_id, *, actor, operation_id, expected_version, subjects, publish_event_details,
            all_attended=False, confirmed_count=None):
    from apps.events import event_authority
    event = event_authority.get_event(actor, event_id, None)
    if (not isinstance(subjects, list) or not (0 if all_attended else 1) <= len(subjects) <= MAX_BATCH
            or not isinstance(publish_event_details, (bool, type(None)))):
        raise ValidationError({"subjects": gettext("Choose 1–10000 certificate subjects.")})
    encoded = json.dumps(subjects, sort_keys=True, separators=(",", ":"))
    if len({json.dumps(row, sort_keys=True) for row in subjects}) != len(subjects):
        raise ValidationError({"subjects": gettext("Subjects must be unique.")})
    digest = hashlib.sha256(json.dumps([encoded, expected_version, publish_event_details, all_attended, confirmed_count]).encode()).hexdigest()
    if all_attended:
        allowed = unit_scope.allowed_ids(actor, event.makerspace_id)  # "everyone" is this actor's unit
        subjects = attended_subjects(event_id, allowed)
    from apps.events.services_capabilities import admit_capabilities
    admit_capabilities(event, "certificates.batches.enqueue", actor=actor,
        revalidate=lambda fresh: event_authority.require(fresh_actor(actor), fresh, None))
    prepared = prepare_issuance(event_id, subjects, for_issue=False, actor=actor)
    with event_command(event_id, actor=actor, account_ids=prepared.account_ids,
                       revalidate=prepared.revalidate, command="certificates.batches.enqueue") as (event, actor):
        previous = CertificateIssueBatch.objects.filter(event=event, operation_id=operation_id).first()
        if previous:
            if previous.request_sha256 != digest or previous.actor_id != actor.pk:
                raise ProgrammeConflict(gettext("Operation ID was already used."), code="operation_conflict")
            return previous
        require_version(event, expected_version)
        if all_attended:
            if (subjects != attended_subjects(event.pk, allowed) or not 1 <= len(subjects) <= MAX_BATCH
                    or confirmed_count != len(subjects)):
                raise ProgrammeConflict(gettext("Attendance count changed. Preview again."), code="eligibility_changed")
        _require_unit(actor, event, prepared, subjects)
        for item in subjects:
            require_subject(event, **item, actor=actor,
                            prepared=prepared.recipient(item["subject_kind"], item["subject_id"]))
        publish = _publication(actor, event, publish_event_details)
        if publish:
            policy, _ = EventCertificatePublicationPolicy.objects.get_or_create(event=event)
            policy.enabled, policy.version = True, policy.version + 1
            policy.save(update_fields=("enabled", "version", "changed_at"))
            record(actor, "event.certificate_publication_enabled", makerspace=event.makerspace,
                   target=policy, meta={"version": policy.version})
        batch = CertificateIssueBatch.objects.create(event=event, actor=actor,
                operation_id=operation_id, request_sha256=digest, version=advance(event),
                public_verification_enabled=publish)
        for item in subjects:
            CertificateIssueBatchItem.objects.create(batch=batch, **item)
        record(actor, "event.certificate_batch_created", makerspace=event.makerspace,
               target=batch, meta={"count": len(subjects), "publish_event_details": publish})
        from .tasks import dispatch_batch
        transaction.on_commit(lambda: dispatch_batch(batch.pk), robust=True)
        return batch


def run_chunk(batch_id):
    identity = CertificateIssueBatch.objects.select_related("actor").get(pk=batch_id)
    # Live full-manager authority is required again after queue delay or revocation.
    from django.http import Http404
    from apps.events.event_authority import _active
    if not _active(identity.actor):
        raise Http404
    from apps.events import event_authority
    event_authority.get_event(identity.actor, identity.event_id, None)
    from apps.events.services_capabilities import admit_capabilities
    admit_capabilities(event_authority.get_event(identity.actor, identity.event_id, None), "certificates.batches.run_chunk",
        actor=identity.actor, revalidate=lambda fresh: event_authority.require(fresh_actor(identity.actor), fresh, None))
    candidates = list(identity.items.filter(state="queued").order_by("pk")[:CHUNK_SIZE])
    preparations, unprepared = {}, {}
    for item in candidates:
        try:
            preparations[item.pk] = prepare_issuance(identity.event_id,
                [{"subject_kind": item.subject_kind, "subject_id": item.subject_id, "kind": item.kind}], actor=identity.actor)
        except item_failures.PERMANENT as error:
            preparations[item.pk], unprepared[item.pk] = None, item_failures.code_for(error)
    accounts = {pk for prep in preparations.values() if prep for pk in prep.account_ids}

    def revalidate(event):
        for prep in preparations.values():
            if prep:
                prep.revalidate(event)

    with event_command(identity.event_id, actor=identity.actor, account_ids=accounts,
                       revalidate=revalidate, command="certificates.batches.run_chunk") as (event, actor):
        batch = CertificateIssueBatch.objects.select_for_update().get(pk=batch_id)
        if batch.state == "completed":
            return batch
        items = batch.items.select_for_update().filter(state="queued", pk__in=preparations).order_by("pk")
        batch.state = "running"
        batch.save(update_fields=("state",))
        record(actor, "event.certificate_batch_started", makerspace=event.makerspace, target=batch)
        for item in items:
            prepared = preparations[item.pk]
            if prepared is None:
                item.state, item.error_code = "failed", unprepared[item.pk]
            else:
                try:
                    # A savepoint per certificate: one that cannot be made undoes only itself. A database
                    # error is not caught, so the chunk rolls back and the next tick retries it.
                    with transaction.atomic():
                        item.certificate = create_for_subject_locked(event,
                            subject_kind=item.subject_kind, subject_id=item.subject_id, kind=item.kind,
                            award_id=item.award_id, result_revision_id=item.result_revision_id, actor=actor,
                            public_verification_enabled=batch.public_verification_enabled, prepared=prepared)
                    item.state = "completed"
                except item_failures.PERMANENT as error:
                    item.state, item.error_code = "failed", item_failures.code_for(error)
            item.save(update_fields=("certificate", "state", "error_code"))
            record(actor, "event.certificate_batch_item_processed", makerspace=event.makerspace,
                   target=item, meta={"state": item.state, "error_code": item.error_code})
        if not batch.items.filter(state="queued").exists():
            batch.state, batch.completed_at = "completed", timezone.now()
            batch.save(update_fields=("state", "completed_at"))
            record(actor, "event.certificate_batch_completed", makerspace=event.makerspace, target=batch)
            if batch.items.filter(state="failed").exists():
                batch_notices.tell_issuer(event, batch.pk)
        return batch


def _publication(actor, event, requested):
    """Whether this batch publishes. Switching verification on is event-wide (decision 2237): an explicit
    request from unit-limited staff is refused, the default (None) issues without publishing."""
    if requested is False:
        return False
    if (not is_narrowed(actor, event.makerspace_id, unit_scope.ACTION)
            or EventCertificatePublicationPolicy.objects.filter(event=event, enabled=True).exists()):
        return True
    if requested:
        require_space_wide(actor, event.makerspace_id, unit_scope.ACTION)
    return False


def _require_unit(actor, event, prepared, subjects):
    """A unit-limited manager names only their unit's people (2196): the same 404 as a missing subject."""
    allowed = unit_scope.allowed_ids(actor, event.makerspace_id)
    if allowed is not None and any(prepared.recipient(item["subject_kind"], item["subject_id"]).member_id not in allowed
                                   for item in subjects):
        raise NotFound()


def attended_rows(event_id, member_ids=None):
    """Attended registrations a certificate can name, narrowed to `member_ids` when the actor has a unit limit."""
    from apps.events.models_registration import EventRegistration
    rows = EventRegistration.objects.filter(event_id=event_id, status="attended", member__isnull=False)
    if member_ids is not None:
        rows = rows.filter(member_id__in=member_ids)
    return rows


def attended_subjects(event_id, member_ids=None):
    rows = attended_rows(event_id, member_ids)
    return [{"subject_kind": "registration", "subject_id": pk, "kind": "attendance"}
            for pk in rows.order_by("pk").values_list("pk", flat=True)[:MAX_BATCH+1]]


def project(batch, *, viewer=None, failures_page=1):
    return {"id": batch.pk, "event_id": batch.event_id, "version": batch.version,
            "state": batch.state, "allowed_actions": [],
            "total": batch.items.count(), "completed": batch.items.filter(state="completed").count(),
            "failed": batch.items.filter(state="failed").count(),
            "failures": item_failures.describe(batch, viewer=viewer, page=failures_page)}
