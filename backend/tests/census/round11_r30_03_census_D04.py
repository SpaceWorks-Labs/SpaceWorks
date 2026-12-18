"""Round 30 shard 03 (decisions 627, 760, 1012): staged-form file uploads on ``round11_r23_world_stage_census_D04.stage_world`` (New York space), real function bodies.

The assignment (opens ``end - 10 d``) is a real ``activate_locked`` row; assets are persisted rows; only the S3 signer and the scanner choice are doubles.

* ``upload_policy.resolve_reference``         a reference resolves while ``now < expires_at`` (STRICT: the expiry instant itself refuses); no expiry resolves
* ``tasks.recover_stage_files_task``          recovery picks ``uploaded`` assets with ``expires_at > now`` (strict) whose lease is empty or ``<= now`` (inclusive)
* ``upload_workflow.attach_locked``           attach stamps ``attached_at = now`` and moves ``expires_at`` to the event end plus the snapshotted retention days (ELAPSED days)
* ``upload_workflow.finish_validation_locked`` a result lands only while ``lease_until > now`` (the lease instant is lost); a transient failure re-leases ``2**attempts`` minutes
* ``upload_commands.complete``                an upload completes while ``now < expires_at`` (410 ``stage_file_expired`` at the instant)
* ``upload_commands.delete``                  the expiry stamp and the cleanup locator are due exactly at the clock instant
* ``upload_commands._create``                 the presign is bounded by the assignment due date to whole seconds: ``asset_expired`` (410) under one second left, ``stage_response_closed`` from the due instant
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_r23_world_stage_census_D04 import DAY, assign, freeze, outer, stage_world
from tests.census.scenarios_census_D04 import EDGE, key

SECOND = timedelta(seconds=1)
FILE_Q = {"id": "file", "label": "File", "type": "file", "required": False,
          "file": {"purpose": "stage_form_file", "max_files": 5, "max_bytes_each": 10485760}}
READY = {"actual_bytes": 128, "scan_status": "clean", "canonical_mime": "image/png", "sha256": "a" * 64}
_S = "events.staged_forms."


def _world(case, patch, *, due=None):
    w = stage_world(case, patch)
    with outer(w) as (event, locks):
        w.assignment = assign(w, locks, w.end - 10 * DAY, due or w.end + 10 * DAY, questions=[FILE_Q])
    w.response = w.assignment.response
    return w


def _asset(w, **values):
    from apps.events.staged_forms.upload_models import StageFileCleanup, StageFormAsset
    token = uuid4().hex
    row = StageFormAsset.objects.create(
        event=w.event, assignment=w.assignment, owner_member=w.owner, form_revision=w.assignment.pinned_form_revision, question_id="file",
        expected_bytes=128, declared_mime="image/png", original_filename="f.png", staging_key=f"s/{token}", object_key=f"o/{token}",
        scanner_policy="none", **values)
    StageFileCleanup.objects.create(source_asset_id=row.pk, tenant_id=w.space.pk, event_id_snapshot=w.event.pk, bucket="b",
                                    staging_key=row.staging_key, object_key=row.object_key,
                                    not_before=w.end, next_attempt_at=w.end)
    return row


def _code(call):
    from apps.payments.event_payouts.errors import PayoutError
    from apps.makerspaces.private_upload_transport import PrivateTransportError
    try:
        call()
    except PayoutError as error:
        return str(error.detail["code"])
    except PrivateTransportError as error:
        return error.code
    return "ok"


def reference(invoke, case, patch):
    from apps.events.staged_forms.upload_policy import resolve_reference
    w = _world(case, patch)
    question = {"id": "file", "file": {"purpose": "stage_form_file", "max_bytes_each": 1024}}
    for expires, wanted in ((w.end, (True, False, False)), (None, (True, True, True))):
        row = _asset(w, state="ready", expires_at=expires, **READY)
        ref = {"asset_id": row.pk, "generation": row.generation, "sha256": row.sha256}
        for at, ok in zip((w.end - EDGE, w.end, w.end + EDGE), wanted, strict=True):
            freeze(patch, at)
            assert resolve_reference(assignment=w.assignment, question=question, reference=ref) is ok, (case.name, expires, at)


def recover(invoke, case, patch):
    from apps.events.staged_forms import tasks, upload_jobs
    from apps.events.staged_forms.upload_models import StageFormAsset
    w = _world(case, patch)
    seen = []
    patch.setattr(upload_jobs, "validate_asset", lambda pk: seen.append(pk))
    for expires, lease, wanted in ((w.end, None, (1, 0, 0)), (w.end + 10 * DAY, w.end, (0, 1, 1))):
        StageFormAsset.objects.filter(event=w.event).delete()
        row = _asset(w, state="uploaded", expires_at=expires, lease_until=lease)
        for at, count in zip((w.end - EDGE, w.end, w.end + EDGE), wanted, strict=True):
            freeze(patch, at)
            del seen[:]
            assert tasks.recover_stage_files_task() == count and seen == ([row.pk] if count else []), (case.name, expires, lease, at)


def attach(invoke, case, patch):
    from apps.events.staged_forms.upload_models import StageFileCleanup
    from apps.events.staged_forms.upload_workflow import attach_locked
    w = _world(case, patch)
    for days in (1, 30):
        row = _asset(w, state="ready", expires_at=w.end, retention_days_snapshot=days, **READY)
        freeze(patch, w.end)
        attach_locked(row, response=w.response)
        row.refresh_from_db()
        expires = w.event.ends_at + timedelta(days=days)
        assert (row.state, row.attached_at, row.expires_at) == ("attached", w.end, expires), (case.name, days)
        locator = StageFileCleanup.objects.get(source_asset_id=row.pk)
        assert locator.not_before == locator.next_attempt_at == expires, (case.name, days)


def finish(invoke, case, patch):
    from apps.events.staged_forms.upload_workflow import finish_validation_locked
    w = _world(case, patch)
    for at, ok in ((w.end - EDGE, True), (w.end, False), (w.end + EDGE, False)):
        token = uuid4()
        row = _asset(w, state="validating", lease_token=token, lease_until=w.end, attempts=3)
        freeze(patch, at)
        got = _code(lambda: finish_validation_locked(row, token=token, result=dict(READY)))
        row.refresh_from_db()
        assert (got, row.state) == (("ok", "ready") if ok else ("stage_file_lease_lost", "validating")), (case.name, at)
    token = uuid4()
    row = _asset(w, state="validating", lease_token=token, lease_until=w.end, attempts=3)
    freeze(patch, w.end - EDGE)
    finish_validation_locked(row, token=token, error_code="scanner_unavailable")
    row.refresh_from_db()
    assert (row.state, row.lease_token, row.lease_until) == ("validating", token, w.end - EDGE + timedelta(minutes=8)), case.name


def _data(row, **extra):
    return {"operation_id": uuid4(), "expected_version": row.version, **extra}


def complete(invoke, case, patch):
    from apps.events.staged_forms import upload_commands
    w = _world(case, patch)
    for at, ok in ((w.end - EDGE, True), (w.end, False), (w.end + EDGE, False)):
        row = _asset(w, state="initiated", expires_at=w.end)
        freeze(patch, at)
        got = _code(lambda: upload_commands.complete(event_id=w.event.pk, stage_form_id=w.assignment.stage_form_id, actor=w.owner,
                                                     asset_id=row.pk, data=_data(row, generation=1)))
        row.refresh_from_db()
        assert (got, row.state) == (("ok", "uploaded") if ok else ("stage_file_expired", "initiated")), (case.name, at)


def delete(invoke, case, patch):
    from apps.events.staged_forms import upload_commands
    from apps.events.staged_forms.upload_models import StageFileCleanup
    w = _world(case, patch)
    for at in (w.end - EDGE, w.end, w.end + EDGE):
        row = _asset(w, state="initiated", expires_at=w.end + 10 * DAY)
        freeze(patch, at)
        upload_commands.delete(event_id=w.event.pk, stage_form_id=w.assignment.stage_form_id, actor=w.owner, asset_id=row.pk, data=_data(row))
        row.refresh_from_db()
        locator = StageFileCleanup.objects.get(source_asset_id=row.pk)
        assert (row.state, row.expired_at, locator.not_before, locator.next_attempt_at) == ("expired", at, at, at), (case.name, at)


def create(invoke, case, patch):
    from apps.events.staged_forms import upload_commands, upload_jobs
    from apps.events.staged_forms.upload_models import StageFormAsset
    w = _world(case, patch, due=None)
    from apps.events.staged_forms.response_models import StageFormAssignment
    StageFormAssignment.objects.filter(pk=w.assignment.pk).update(base_due_at=w.end, effective_due_at=w.end)
    signed = []

    class Store:
        def initialize(self, request):
            signed.append(request)
            return NS(method="POST", url="https://upload.invalid", fields={"key": request.staging.key}, expires_at=request.not_after, generation=request.generation)
    patch.setattr("apps.events.staged_forms.storage.storage", Store)
    patch.setattr(upload_jobs, "scan_options", lambda: {"backend": "none"})
    rows = ((w.end - 2 * SECOND, "ok", w.end), (w.end - SECOND, "ok", w.end), (w.end - SECOND + EDGE, "asset_expired", None), (w.end, "stage_response_closed", None))
    for at, wanted, not_after in rows:
        w.assignment.refresh_from_db()
        w.response.refresh_from_db()
        del signed[:]
        before = StageFormAsset.objects.filter(event=w.event).count()
        freeze(patch, at)
        got = _code(lambda: upload_commands.create(event_id=w.event.pk, stage_form_id=w.assignment.stage_form_id, actor=w.owner, data=_data(
            w.assignment, expected_response_version=w.response.version, question_id="file", size_bytes=128, mime="image/png", filename="f.png")))
        assert got == wanted, (case.name, at, got)
        if wanted == "ok":
            assert [r.not_after for r in signed] == [not_after], (case.name, at)
            assert StageFormAsset.objects.filter(event=w.event).latest("pk").expires_at == at + timedelta(hours=24), (case.name, at)
        else:
            assert signed == [], (case.name, at)
        # a durable reservation exists once the clock let the command pass its window check, even when the signer is refused
        assert StageFormAsset.objects.filter(event=w.event).count() == before + (0 if wanted == "stage_response_closed" else 1), (case.name, at)


_ROWS = (("upload_policy", "resolve_reference", reference), ("tasks", "recover_stage_files_task", recover), ("upload_workflow", "attach_locked", attach),
         ("upload_workflow", "finish_validation_locked", finish), ("upload_commands", "complete", complete), ("upload_commands", "delete", delete),
         ("upload_commands", "_create", create))
CASES = {key(_S + module, name): (lambda fn: (lambda case, patch: fn(None, case, patch)))(fn) for module, name, fn in _ROWS}
DATABASE_CASES = set(CASES)
