"""Round 31 shard 03 (decisions 627, 760, 1012): staged-form commands on ``round11_r23_world_stage_census_D04.stage_world`` (New York space), real function bodies.

Each probe builds a FRESH assignment (a real ``activate_locked`` row whose clock columns are then set to the boundary) and runs the command at ``end - 1us``, ``end``, ``end + 1us``.

* ``response_workflow.submit_locked``       a draft save needs ``opens_at <= now < effective_due_at`` (open INCLUSIVE, due EXCLUSIVE); the in-window outcome is told apart from ``stage_response_closed`` by the
                                            next gate (``event_date_changed``, fed by a prepared double that carries a stale date revision)
* ``assignment_workflow.manage``            an extension needs ``due_at > max(now, opens_at)`` strictly (``invalid_stage_deadline`` 400 at the instant)
* ``stage_workflow.request_activation``     an activation needs ``due_at > now`` strictly (``activation_confirmation_required`` at the instant)
* ``upload_jobs._validate_asset``           validation starts only while ``now < asset.expires_at``; at the instant the worker marks it expired and makes cleanup due
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_r23_world_stage_census_D04 import DAY, assign, freeze, outer, stage_world
from tests.census.scenarios_census_D04 import EDGE, key

_S = "events.staged_forms."


def _code(call):
    from apps.makerspaces.private_upload_transport import PrivateTransportError
    from apps.payments.event_payouts.errors import PayoutError
    try:
        call()
    except PayoutError as error:
        return str(error.detail["code"])
    except PrivateTransportError as error:
        return error.code
    return "ok"


def _assignment(w, opens, due, **values):
    with outer(w) as (event, locks):
        return assign(w, locks, opens, due, **values)


def submit(case, patch):
    from apps.events.staged_forms.response_workflow import submit_locked
    w = stage_world(case, patch)
    end = w.end
    for opens, due, wanted in ((end - 10 * DAY, end, ("event_date_changed", "stage_response_closed", "stage_response_closed")),
                               (end, end + 10 * DAY, ("stage_response_closed", "event_date_changed", "event_date_changed"))):
        for at, want in zip((end - EDGE, end, end + EDGE), wanted, strict=True):
            assignment = _assignment(w, opens, due)
            response = assignment.response
            data = {"expected_version": response.version, "expected_assignment_version": assignment.version}
            freeze(patch, at)
            with outer(w) as (event, locks):
                got = _code(lambda: submit_locked(event=event, actor=w.owner, response=response, assignment=assignment,
                                                  prepared=NS(event_date_revision=-1), data=data, locks=locks, submit=False))
            assert got == want, (case.name, opens == end, at, got)


def _manage_data(assignment, response, **extra):
    return {"operation_id": uuid4(), "expected_version": assignment.version, "expected_response_version": response.version,
            "expected_stage_form_version": assignment.stage_form.version, "confirmed": True, "reason_code": "census", "reason": "Boundary proof", **extra}


def manage(case, patch):
    from apps.events.staged_forms.assignment_workflow import manage as command
    w = stage_world(case, patch)
    end = w.end
    for at, want in ((end - EDGE, "ok"), (end, "invalid_stage_deadline"), (end + EDGE, "invalid_stage_deadline")):
        assignment = _assignment(w, end - 20 * DAY, end - 10 * DAY)
        response = assignment.response
        freeze(patch, at)
        got = _code(lambda: command(event_id=w.event.pk, actor=w.manager, assignment_id=assignment.pk, action="extend",
                                    data=_manage_data(assignment, response, due_at=end)))
        assignment.refresh_from_db()
        assert got == want, (case.name, at, got)
        assert assignment.effective_due_at == (end if want == "ok" else end - 10 * DAY), (case.name, at)


def activation(case, patch):
    from apps.events.staged_forms.stage_workflow import request_activation
    from apps.events.staged_forms.work_models import StageActivationJob
    w = stage_world(case, patch)
    end = w.end
    for at, want in ((end - EDGE, "ok"), (end, "activation_confirmation_required"), (end + EDGE, "activation_confirmation_required")):
        definition = _assignment(w, end - 20 * DAY, end - 10 * DAY).stage_form
        before = StageActivationJob.objects.filter(event=w.event).count()
        freeze(patch, at)
        data = {"preview": False, "operation_id": uuid4(), "expected_version": definition.version, "confirmed": True, "due_at": end,
                "participant_ids": [w.owner.pk]}
        got = _code(lambda: request_activation(event_id=w.event.pk, actor=w.manager, stage_form_id=definition.pk, data=data))
        assert got == want, (case.name, at, got)
        assert StageActivationJob.objects.filter(event=w.event).count() == before + (want == "ok"), (case.name, at)


def validate(case, patch):
    from apps.events.staged_forms import upload_jobs
    from apps.events.staged_forms.upload_models import StageFileCleanup, StageFormAsset
    w = stage_world(case, patch)
    end = w.end
    assignment = _assignment(w, end - 10 * DAY, end + 10 * DAY)

    class Store:
        def read_uploaded(self, asset):
            raise RuntimeError("storage down")
    for expires, wanted in ((end, ("validating", "expired", "expired")), (None, ("validating",) * 3)):
        for at, want in zip((end - EDGE, end, end + EDGE), wanted, strict=True):
            token = uuid4().hex
            row = StageFormAsset.objects.create(
                event=w.event, assignment=assignment, owner_member=w.owner, form_revision=assignment.pinned_form_revision, question_id="file",
                expected_bytes=128, declared_mime="image/png", original_filename="f.png", staging_key=f"s/{token}", object_key=f"o/{token}",
                scanner_policy="none", state="uploaded", expires_at=expires)
            StageFileCleanup.objects.create(source_asset_id=row.pk, tenant_id=w.space.pk, event_id_snapshot=w.event.pk, bucket="b",
                                            staging_key=row.staging_key, object_key=row.object_key, not_before=end, next_attempt_at=end)
            freeze(patch, at)
            got = upload_jobs._validate_asset(row, store=Store())
            row.refresh_from_db()
            assert (got, row.state) == (want, want), (case.name, expires, at)
            if want == "validating":
                assert (row.error_code, row.attempts, row.lease_until) == ("storage_unavailable", 1, at + timedelta(minutes=2))
            else:
                assert (row.expired_at, row.attempts, row.lease_until) == (at, 0, None)
                cleanup = StageFileCleanup.objects.get(source_asset_id=row.pk)
                assert (cleanup.not_before, cleanup.next_attempt_at) == (at, at)


CASES = {key(_S + "response_workflow", "submit_locked"): submit, key(_S + "assignment_workflow", "manage"): manage,
         key(_S + "stage_workflow", "request_activation"): activation, key(_S + "upload_jobs", "_validate_asset"): validate,
         key(_S + "upload_jobs", "validation_editable"): validate}
DATABASE_CASES = set(CASES)
