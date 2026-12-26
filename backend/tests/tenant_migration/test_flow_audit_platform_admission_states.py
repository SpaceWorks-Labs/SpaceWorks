"""FLOW-PLATFORM: disclosure approvals and PORTABLE export jobs edited in every state (decision 1123).

Approval: active / revoked / stale (the closure changed). Export job: pending / running / available / expired /
failed. Every refusal writes no audit row and changes nothing.
"""
import shutil
import subprocess
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts import pii_access
from apps.audit.models import AuditLog
from apps.data_export.models import DataExportJob
from apps.tenant_migration import admission
from apps.tenant_migration.models import DisclosureClosureApproval
from tests.r2_superadmin_local.helpers import api, manager, space, superadmin
from tests.tenant_migration.source_ready import source_ready  # noqa: F401 (fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("source_ready")]
BASE = "/api/v1/admin/makerspace"


def _approve(lab, root):
    closure = admission.compute_pending_closure(lab)
    return admission.approve_closure(
        actor=root, makerspace=lab, digest=closure["digest"],
        decisions=[{"user_id": item["id"], "approved": True} for item in closure["identities"]])


def _audited(action):
    return AuditLog.objects.filter(action=action).count()


def test_revoking_is_scoped_to_the_space_and_audited_once():
    lab, other = space("adm-revoke"), space("adm-other")
    root = superadmin()
    approval = _approve(lab, root)
    client = api(root)
    assert client.post(f"{BASE}/{other.pk}/tenant-migration/disclosure-approvals/{approval.pk}/revoke"
                       ).status_code == 404  # another space's id never reaches the row
    approval.refresh_from_db()
    assert approval.revoked_at is None
    url = f"{BASE}/{lab.pk}/tenant-migration/disclosure-approvals/{approval.pk}/revoke"
    assert client.post(url).status_code == 200
    assert client.post(url).status_code == 200  # revoking twice is a no-op
    approval.refresh_from_db()
    assert approval.revoked_at is not None and _audited("tenant_migration.disclosure_revoked") == 1
    zero = "00000000-0000-0000-0000-000000000000"
    assert client.post(f"{BASE}/{lab.pk}/tenant-migration/disclosure-approvals/{zero}/revoke").status_code == 404


def test_an_approval_needs_the_current_closure_digest_and_a_decision_for_everyone():
    lab = space("adm-approve")
    manager(lab)  # a staff identity is part of the closure
    root = superadmin()
    client = api(root)
    url = f"{BASE}/{lab.pk}/tenant-migration/disclosure-approvals"
    early = client.post(url, {"digest": "0" * 64, "decisions": []}, format="json")
    assert (early.status_code, early.json()["code"]) == (403, "pii_access_required")  # the window comes first
    pii_access.open_grant(root, lab, "Exporting the space for its move")
    closure = admission.compute_pending_closure(lab)
    stale = client.post(url, {"digest": "0" * 64, "decisions": []}, format="json")
    # decisions 1133/1145: exact status and code (every TenantMigrationProtocolError is a typed 409)
    assert (stale.status_code, stale.json()["code"]) == (409, "closure_changed")
    assert not DisclosureClosureApproval.objects.exists()
    partial = client.post(url, {"digest": closure["digest"], "decisions": []}, format="json")
    assert (partial.status_code, partial.json()["code"]) == (409, "closure_admission_failed")
    assert not DisclosureClosureApproval.objects.exists()
    assert _audited("tenant_migration.disclosure_approved") == 0
    full = client.post(url, {"digest": closure["digest"], "decisions": [
        {"user_id": item["id"], "approved": True} for item in closure["identities"]]}, format="json")
    assert full.status_code == 201 and _audited("tenant_migration.disclosure_approved") == 1


def test_an_export_is_refused_for_a_foreign_a_revoked_or_an_unknown_approval(tmp_path):
    if not all(shutil.which(binary) for binary in ("age", "age-keygen")):
        pytest.skip("the export request validates a real age recipient")
    identity = tmp_path / "target.key"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    recipient = subprocess.run(["age-keygen", "-y", str(identity)], check=True, capture_output=True,
                               text=True).stdout.strip()
    lab, other = space("adm-export"), space("adm-export-other")
    root = superadmin()
    pii_access.open_grant(root, lab, "Exporting the space for its move")
    client = api(root)
    url = f"{BASE}/{lab.pk}/tenant-migration/exports"
    foreign = _approve(other, root)
    assert client.post(url, {"approval_id": str(foreign.pk), "target_age_recipient": recipient}, format="json"
                       ).status_code == 404
    mine = _approve(lab, root)
    admission.revoke_approval(actor=root, approval=mine)
    refused = client.post(url, {"approval_id": str(mine.pk), "target_age_recipient": recipient}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (409, "closure_changed")
    assert not DataExportJob.objects.filter(makerspace=lab, fidelity="PORTABLE").exists()
    zero = "00000000-0000-0000-0000-000000000000"
    assert client.post(url, {"approval_id": zero, "target_age_recipient": recipient}, format="json"
                       ).status_code == 404
    assert client.post(url, {"approval_id": str(mine.pk), "target_age_recipient": "nope"}, format="json"
                       ).status_code == 400


def _job(lab, status, *, expired=False):
    from apps.tenant_migration.models import TenantMigrationExportJob

    owner = superadmin(f"job-root-{lab.slug}")
    job = DataExportJob.objects.create(
        makerspace=lab, requested_by=owner, fidelity="PORTABLE", status=status,
        object_key=f"data-exports/{lab.slug}-{status}.tar.age",
        expires_at=timezone.now() + (timedelta(minutes=-1) if expired else timedelta(days=1)))
    approval = _approve(lab, owner)
    TenantMigrationExportJob.objects.create(export_job=job, disclosure_approval=approval,
                                            closure_digest=approval.closure_digest, target_age_recipient="age1x")
    return job


@pytest.mark.parametrize("status", [s.value for s in DataExportJob.Status])
def test_an_export_download_url_is_issued_only_for_an_available_unexpired_job(status):
    lab = space(f"adm-dl-{status}")
    job = _job(lab, status)
    response = api(superadmin()).post(f"{BASE}/{lab.pk}/tenant-migration/exports/{job.pk}/download-url")
    if status == DataExportJob.Status.AVAILABLE:
        assert response.status_code == 200
    else:
        assert (response.status_code, response.json()["code"]) == (400, "invalid_request")
        job.refresh_from_db()
        assert job.download_token_digest in ("", None)


def test_an_expired_available_export_gets_no_download_url():
    lab = space("adm-dl-expired")
    job = _job(lab, DataExportJob.Status.AVAILABLE, expired=True)
    response = api(superadmin()).post(f"{BASE}/{lab.pk}/tenant-migration/exports/{job.pk}/download-url")
    assert (response.status_code, response.json()["code"]) == (400, "invalid_request")
