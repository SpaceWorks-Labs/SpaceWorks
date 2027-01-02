"""A real validation worker retains its lease, reservation and attachment state."""
import logging

import pytest

from apps.audit.models import AuditLog
from apps.events.staged_forms import upload_jobs, upload_workflow
from apps.events.staged_forms.response_models import StageFormAssignment, StageFormResponse
from apps.events.staged_forms.storage import StageStorage
from apps.events.staged_forms.upload_models import StageFileCleanup, StageFormAsset
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import StorageFault
from tests.census.faults_census_D06 import FAULTS
from tests.events.staged_forms.conftest import definition, participant, stage_env  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_forms]


class StageAvailabilityDiagnosticFailure(AssertionError):
    pass


@pytest.fixture
def stage_upload(stage_env, monkeypatch):
    """Local fixture avoids importing unrelated test modules at worker setup."""
    from types import SimpleNamespace
    from django.db import transaction
    from apps.events.contracts.providers import LockedContext
    from apps.events.programme_locks import fences
    from apps.events.services_core import lock_event_parent
    from apps.events.staged_forms.stage_workflow import activate_locked
    from apps.events.staged_forms.trigger_service import Participant
    from tests.events.admitted_setup_r41_cx11a import admitted

    env = stage_env
    with admitted(env.event, env.manager, command="staged_forms.transactions.command",
                  permission="manage_registrations"):
        registration, application = participant(env)
        form = definition(env, questions=[{"id": "file", "label": "File", "type": "file", "required": True,
            "file": {"purpose": "stage_form_file", "max_files": 2, "max_bytes_each": 10485760}}])
        with transaction.atomic(), fences(tenant_ids=(env.space.pk,), account_ids=(env.owner.pk,)):
            event = lock_event_parent(env.event).get()  # the space before its event, as activation does
            locks = LockedContext(event_id=event.pk, tenant_ids=(env.space.pk,), account_ids=(env.owner.pk,))
            assignment = activate_locked(definition=form,
                subject=Participant(event, env.owner.pk, registration, application), locks=locks)
    monkeypatch.setattr(upload_jobs, "scan_options", lambda: {"backend": "none"})
    signed = []
    class Store:
        bucket = "test-private"
        def initialize(self, request):
            signed.append(request)
            return SimpleNamespace(method="POST", url="https://upload.invalid", fields={"key": request.staging.key},
                expires_at=request.not_after, generation=request.generation)
    monkeypatch.setattr("apps.events.staged_forms.storage.storage", Store)
    return env, form, assignment, signed


def create_file(env, form, assignment):
    from uuid import uuid4
    return upload_workflow.create(event_id=env.event.pk, stage_form_id=form.pk, actor=env.owner, data={
        "operation_id": uuid4(), "expected_version": assignment.version,
        "expected_response_version": assignment.response.version, "question_id": "file", "size_bytes": 128,
        "mime": "image/png", "filename": "private-filename.png"})


def _snapshot():
    return {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (StageFormAssignment, StageFormResponse, StageFileCleanup)}


@pytest.mark.xfail(strict=True, raises=StageAvailabilityDiagnosticFailure, reason=
    "CENSUS-D06-15: d06f1-1 confirms staged validation retry lacks storage_unavailable diagnostic")
@pytest.mark.parametrize("fault", FAULTS)
def test_stage_worker_keeps_retry_lease_and_never_attaches_on_storage_failure(
        fault, stage_upload, caplog):
    from uuid import uuid4
    env, form, assignment, _signed = stage_upload
    created = create_file(env, form, assignment)
    upload_workflow.complete(event_id=env.event.pk, stage_form_id=form.pk, actor=env.owner,
        asset_id=created["asset_id"], data={"operation_id": uuid4(), "expected_version": 1, "generation": 1})
    asset = StageFormAsset.objects.get(pk=created["asset_id"])
    baseline = _snapshot()
    original = StageFormAsset.objects.filter(pk=asset.pk).values().get()
    audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
    site = next(site for site in sites_for("event_storage_completion")
                if site.owner == "StageStorage.read_uploaded" and site.callee.endswith("head_object"))
    injected = StorageFault(site, fault)
    caplog.set_level(logging.WARNING)
    assert upload_jobs.validate_asset(asset.pk, store=StageStorage(injected.sdk, injected.sdk, "private")) == "validating"
    injected.reached()
    asset.refresh_from_db()
    assert (asset.state, asset.error_code, asset.attempts, asset.sha256, asset.final_version_id,
            asset.actual_bytes, asset.attached_at) == ("validating", "storage_unavailable", 1, "", "", None, None)
    assert asset.lease_token is not None and asset.lease_until is not None
    assert _snapshot() == baseline
    after = StageFormAsset.objects.filter(pk=asset.pk).values().get()
    mutable = {"state", "error_code", "attempts", "lease_token", "lease_until", "version"}
    assert {k: v for k, v in after.items() if k not in mutable} == {
        k: v for k, v in original.items() if k not in mutable}
    assert list(AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk").values_list("action", flat=True)) == [
        "event.stage_file.validating", "event.stage_file.validation_result"]
    assert injected.sdk.put_object.call_count == 0
    logs = [r for r in caplog.records if r.name.startswith("apps.events.")
            and r.__dict__.get("error_code") == "storage_unavailable"]
    if len(logs) != 1:
        raise StageAvailabilityDiagnosticFailure("Expected one sanitized storage failure diagnostic")
