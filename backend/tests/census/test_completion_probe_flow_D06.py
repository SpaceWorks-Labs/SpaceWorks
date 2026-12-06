"""Every selected qualification site invalidates the durable proof on failure."""
import logging

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.operations.models import StorageCapabilityState
from apps.storage_capabilities import CapabilityError, verification
from tests.cloud.storage.test_contracts import contract
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import StorageFault, unavailable
from tests.census.completion_probe_store_D06 import ProbeStore
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_platform, pytest.mark.area_audit]

OWNERS = {
    "apps/storage_capabilities/probes.py": ("inspect_bucket", "probe_conditional_create.put", "_read"),
    "apps/storage_capabilities/operation_probes.py": ("probe_object_operations", "probe_object_lock", "_assert_bytes"),
}


class ProbeAvailabilityDiagnosticFailure(AssertionError):
    pass


def _contract_for(site):
    from dataclasses import replace
    value = contract(presign_methods=frozenset(), conditional_create=False, copy=False, multipart=False)
    if site.owner == "inspect_bucket":
        return replace(value, list_delete_versions=True, cors_management=True)
    if site.owner == "probe_object_lock":
        return replace(value, versioning="enabled", list_delete_versions=True, object_lock=True)
    if site.owner in {"probe_conditional_create.put", "_read"}:
        return replace(value, conditional_create=True)
    return replace(value, copy=True, multipart=True)


def _code(site, fault):
    if fault == "malformed":
        # Botocore parser failures are translated by the outer qualification
        # boundary, even when a narrower inner helper does not classify them.
        return "storage_probe_unknown"
    if site.owner == "inspect_bucket":
        return "storage_probe_unknown"
    if site.owner == "probe_object_lock":
        return "storage_object_lock_unproven"
    if site.owner in {"probe_conditional_create.put", "_read"}:
        return "storage_conditional_create_unknown"
    if site.callee.endswith("abort_multipart_upload"):
        return "storage_probe_cleanup_failed"
    return "storage_operation_probe_unknown"


@pytest.mark.parametrize("site", sites_for("qualification_completion"), ids=lambda site: site.key)
@pytest.mark.parametrize("fault", FAULTS)
def test_qualification_failure_invalidates_only_selected_proof(site, fault, settings, caplog):
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = "host", "full"
    settings.STORAGE_CAPABILITIES_FILE = ""
    value = _contract_for(site)
    injected = StorageFault(site, fault)
    _store = ProbeStore(injected, value)
    if site.callee.endswith("abort_multipart_upload"):
        injected.overrides["upload_part"] = lambda **kw: (_ for _ in ()).throw(unavailable())
    row = StorageCapabilityState.objects.create(identity_fingerprint=value.identity.fingerprint,
        generation=value.generation, configuration_fingerprint=value.fingerprint,
        history_possible=value.versioning != "never_versioned", verified_at=timezone.now(),
        identity={"endpoint": value.identity.endpoint, "region": value.identity.region, "bucket": value.identity.bucket},
        facts={"conditional_create": True})
    original = StorageCapabilityState.objects.filter(pk=row.pk).values().get()
    audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
    caplog.set_level(logging.WARNING)
    error = None
    try:
        verification.verify_and_save(injected.sdk, value,
            object_lock_mode="COMPLIANCE" if value.object_lock else None)
    except Exception as exc:
        error = exc
    expected_hits = 2 if site.owner == "probe_conditional_create.put" else 1
    assert len(injected.hits) == expected_hits, (site.key, injected.hits, injected.calls)
    assert type(error) is CapabilityError
    assert error.code == _code(site, fault)
    row.refresh_from_db()
    assert row.verified_at is None
    after = StorageCapabilityState.objects.filter(pk=row.pk).values().get()
    assert {k: v for k, v in after.items() if k != "verified_at"} == {
        k: v for k, v in original.items() if k != "verified_at"}
    actions = list(AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk").values_list("action", flat=True))
    assert actions == (["storage.object_lock_probe_requested"] if value.object_lock else []) + [
        "storage.capabilities_verification_failed"]
    assert all(body.closed for body in injected.bodies)
    logs = [r for r in caplog.records if r.name.startswith("apps.storage_capabilities")
            and r.__dict__.get("error_code") == error.code]
    if len(logs) != 1:
        raise ProbeAvailabilityDiagnosticFailure("Expected one sanitized qualification failure diagnostic")
