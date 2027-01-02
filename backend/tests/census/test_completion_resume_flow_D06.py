"""The saved-resume worker keeps its retry reservation and never publishes bytes."""
import logging
from uuid import uuid4

import pytest

from apps.accounts.saved_details import assets, storage
from apps.accounts.saved_details.models import MemberSavedAsset, MemberSavedDetail, SavedDetailCommandReceipt
from apps.audit.models import AuditLog
from tests.accounts.saved_details.conftest import owner  # noqa: F401
from tests.accounts.saved_details.test_assets_exports import new_asset, upload  # noqa: F401
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import StorageFault
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_member_accounts]


class ResumeAvailabilityDiagnosticFailure(AssertionError):
    pass


@pytest.mark.parametrize("fault", FAULTS)
def test_resume_worker_preserves_retry_and_saved_details(fault, owner, upload, monkeypatch, caplog):
    asset = new_asset(owner, upload)
    assets.complete_resume(owner.pk, asset.pk, {"operation_id": uuid4(), "expected_version": 1, "generation": 1})
    before = {model._meta.label: list(model.objects.order_by("pk").values())
              for model in (MemberSavedDetail, SavedDetailCommandReceipt)}
    audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
    site = next(site for site in sites_for("artifact_storage_completion")
                if site.owner == "verify_resume" and site.callee.endswith("head_object"))
    injected = StorageFault(site, fault)
    monkeypatch.setattr(storage, "client", lambda **kw: injected.sdk)
    caplog.set_level(logging.WARNING)
    assert assets.validate_resume(asset.pk) is None
    injected.reached()
    asset.refresh_from_db()
    assert (asset.state, asset.failure_code, asset.claim_uuid, asset.size_bytes,
            asset.sha256, asset.final_version_id) == ("validating", "storage_unavailable", None, 10, "", "")
    assert MemberSavedAsset.objects.filter(user=owner).count() == 1
    assert {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (MemberSavedDetail, SavedDetailCommandReceipt)} == before
    assert list(AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk").values_list("action", flat=True)) == [
        "account.saved_resume_validation_claimed", "account.saved_resume_validation_completed"]
    assert (injected.sdk.put_object.call_count, injected.sdk.copy_object.call_count) == (0, 0)
    logs = [r for r in caplog.records if r.name.startswith("apps.accounts.saved_details")
            and r.__dict__.get("error_code") == "storage_unavailable"]
    if len(logs) != 1:
        raise ResumeAvailabilityDiagnosticFailure("Expected one sanitized resume-worker storage diagnostic")
