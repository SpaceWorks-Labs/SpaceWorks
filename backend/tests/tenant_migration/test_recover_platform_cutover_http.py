"""RECOVER-PLATFORM (decision 1217): tenant-migration platform routes CITE-AUDIT sent back to UNCOVERED, driven over HTTP.

Covers, with real rows and exact statuses: pinning a pairing, aborting an importing target (live and closed),
a refused upload start, an export request on a live approval, and the role gate of the disclosure-revoke and
export-download routes (every built-in role, a plain member and anonymous callers).
"""
import hashlib
import shutil
import subprocess
import uuid

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import pii_access
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.tenant_migration import admission
from apps.tenant_migration.deployment_keys import public_deployment_identity
from apps.tenant_migration.models import MigrationReceipt, TenantImportJob
from apps.tenant_migration.models_protocol import MigrationPairing
from tests.fixed_roles.helpers import staff_account
from tests.r2_superadmin_local.helpers import api, space
from tests.tenant_migration.protocol_helpers import DIGEST, external_identity, import_job, superadmin, target_pairing

pytestmark = pytest.mark.django_db
ZERO = uuid.UUID(int=0)


def _audited(action):
    return AuditLog.objects.filter(action=action).count()


def _pairing_body(migration_id=None, digest=DIGEST):
    source, _private = external_identity("source-deployment")
    return {"migration_id": str(migration_id or uuid.uuid4()), "source_tenant_id": "41", "archive_digest": digest,
            "source": source, "target": public_deployment_identity()}


# ---------------------------------------------------------------- pairings


def test_a_superadmin_pins_a_pairing_once_and_a_changed_binding_is_a_409():
    root = api(superadmin("rcp-pair"))
    body = _pairing_body()
    first = root.post(reverse("tenant-migration-pairings"), body, format="json")
    assert first.status_code == 201 and first.json()["migration_id"] == body["migration_id"]
    assert first.json()["source_tenant_id"] == "41" and first.json()["archive_digest"] == DIGEST
    again = root.post(reverse("tenant-migration-pairings"), body, format="json")
    assert again.status_code == 201 and again.json()["id"] == first.json()["id"]
    assert _audited("tenant_migration.pairing_approved") == 1
    other_digest = {**body, "archive_digest": "b" * 64}
    changed = root.post(reverse("tenant-migration-pairings"), other_digest, format="json")
    assert changed.status_code == 409 and changed.json()["code"] == "tenant_migration_conflict"
    assert MigrationPairing.objects.count() == 1 and MigrationPairing.objects.get().archive_digest == DIGEST


def test_a_pairing_with_the_same_deployment_on_both_sides_or_a_bad_digest_pins_nothing():
    root = api(superadmin("rcp-pair-bad"))
    same = {**_pairing_body(), "source": public_deployment_identity()}
    refused = root.post(reverse("tenant-migration-pairings"), same, format="json")
    assert refused.status_code == 409 and refused.json()["code"] == "tenant_migration_conflict"
    bad_digest = root.post(reverse("tenant-migration-pairings"), _pairing_body(digest="zz"), format="json")
    assert bad_digest.status_code == 400 and set(bad_digest.json()) == {"archive_digest"}
    assert not MigrationPairing.objects.exists() and _audited("tenant_migration.pairing_approved") == 0


# ---------------------------------------------------------------- target abort


def _abort(client, job, pairing):
    return client.post(reverse("tenant-migration-target-abort", args=(job.pk, pairing.pk)), {}, format="json")


def test_an_importing_target_is_aborted_with_a_signed_receipt_and_an_active_one_is_refused():
    root = api(superadmin("rcp-abort"))
    pairing, _source, _private = target_pairing(superadmin("rcp-abort-owner"))
    job = import_job(pairing)
    response = _abort(root, job, pairing)
    assert response.status_code == 200, response.json()
    receipt = response.json()["receipt"]
    assert receipt["payload"]["operation"] == MigrationReceipt.Operation.TARGET_ABORT
    target = Makerspace.objects.get(pk=job.target_makerspace_id)
    assert target.lifecycle_state == Makerspace.LifecycleState.ABORTED
    assert _audited("tenant_migration.target_aborted") == 1

    pairing2, _s, _p = target_pairing(superadmin("rcp-abort-owner-2"))
    pairing2_job = import_job(pairing2)
    Makerspace.objects.filter(pk=pairing2_job.target_makerspace_id).update(
        lifecycle_state=Makerspace.LifecycleState.ACTIVE)
    refused = _abort(root, pairing2_job, pairing2)
    assert refused.status_code == 409
    assert Makerspace.objects.get(pk=pairing2_job.target_makerspace_id).lifecycle_state == "active"
    assert _audited("tenant_migration.target_aborted") == 1


def test_an_unknown_job_or_pairing_is_a_404_while_the_real_pair_answers_200():
    root = api(superadmin("rcp-abort-404"))
    pairing, _source, _private = target_pairing(superadmin("rcp-abort-404-owner"))
    job = import_job(pairing)
    ghost_job = type("J", (), {"pk": ZERO})
    ghost_pair = type("P", (), {"pk": ZERO})
    assert _abort(root, ghost_job, pairing).status_code == 404
    assert _abort(root, job, ghost_pair).status_code == 404
    assert TenantImportJob.objects.get(pk=job.pk).target_makerspace.lifecycle_state == "importing"
    assert _abort(root, job, pairing).status_code == 200


# ---------------------------------------------------------------- upload start refused


@pytest.mark.parametrize("payload,fields", [
    ({"source_archive_digest": "Z" * 64, "archive_bytes": 10}, {"source_archive_digest"}),
    ({"source_archive_digest": hashlib.sha256(b"x").hexdigest(), "archive_bytes": 0}, {"archive_bytes"}),
    ({"source_archive_digest": hashlib.sha256(b"x").hexdigest(), "archive_bytes": 10**15}, {"archive_bytes"}),
    ({}, {"source_archive_digest", "archive_bytes"}),
])
def test_an_upload_start_with_an_invalid_digest_or_size_is_a_400_and_creates_nothing(payload, fields, settings, tmp_path):
    settings.BACKUP_OPS_DIR = str(tmp_path / "ops")
    root = api(superadmin("rcp-upload"))
    response = root.post(reverse("tenant-migration-import-upload-start"), payload, format="json")
    assert response.status_code == 400 and set(response.json()) == fields
    assert not TenantImportJob.objects.exists() and not (tmp_path / "ops").exists()
    assert _audited("tenant_migration.import_upload_started") == 0


# ---------------------------------------------------------------- export request


def test_an_export_request_on_a_live_approval_is_accepted_and_audited(monkeypatch, tmp_path):
    if not shutil.which("age-keygen"):
        pytest.skip("the export request validates a real age recipient")
    identity = tmp_path / "target.key"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    recipient = subprocess.run(["age-keygen", "-y", str(identity)], check=True, capture_output=True,
                               text=True).stdout.strip()
    dispatched = []
    monkeypatch.setattr("apps.tenant_migration.views_admission_export.dispatch", lambda *a: dispatched.append(a))
    # Whether this server can move a space at all (decision 2399) has its own tests in test_server_can_move_2399.
    monkeypatch.setattr("apps.tenant_migration.services_export_job.check_server_can_move", lambda _space: None)
    lab = space("rcp-export-live")
    owner = superadmin("rcp-export-owner")
    # The window comes first: opening it is in the history that travels, so the list to approve names who opened it.
    pii_access.open_grant(owner, lab, "Exporting the space for its move")
    closure = admission.compute_pending_closure(lab)
    approval = admission.approve_closure(
        actor=owner, makerspace=lab, digest=closure["digest"],
        decisions=[{"user_id": item["id"], "approved": True} for item in closure["identities"]])
    url = reverse("tenant-migration-exports", args=(lab.pk,))
    response = api(owner).post(url, {"approval_id": str(approval.pk), "target_age_recipient": recipient}, format="json")
    assert response.status_code == 202, response.json()
    assert response.json()["status"] == "pending" and len(dispatched) == 1
    assert _audited("tenant_migration.export_requested") == 1


# ---------------------------------------------------------------- role gate of two per-space routes


def _role_routes(lab):
    approval = f"/api/v1/admin/makerspace/{lab.pk}/tenant-migration/disclosure-approvals/{ZERO}/revoke"
    download = f"/api/v1/admin/makerspace/{lab.pk}/tenant-migration/exports/{ZERO}/download-url"
    return {"tenant-migration-disclosure-revoke": approval, "tenant-migration-export-download-url": download}


@pytest.mark.parametrize("slug", [role.slug for role in ROLE_CATALOG])
def test_no_built_in_role_reaches_the_disclosure_revoke_or_export_download_route(slug):
    lab = space(f"rcp-tm-{slug}".replace("_", "-"))
    client = api(staff_account(lab, f"rcp-tm-actor-{slug}", slug))
    before = set(AuditLog.objects.values_list("pk", flat=True))
    for name, url in _role_routes(lab).items():
        assert client.post(url).status_code == 403, (slug, name)
    added = list(AuditLog.objects.exclude(pk__in=before).exclude(action="rls.capability_used")
                 .values_list("action", flat=True))
    assert added == [], (slug, added)


def test_anonymous_is_401_a_plain_member_404_and_the_superadmin_reaches_the_disclosure_revoke_and_export_download_routes():
    from django.contrib.auth import get_user_model

    lab = space("rcp-tm-anon")
    member = get_user_model().objects.create_user(username="rcp-tm-member", access_status="active")
    for name, url in _role_routes(lab).items():
        assert APIClient().post(url).status_code == 401, name
        assert api(member).post(url).status_code == 404, name  # no staff standing: as if the space were missing
    root = api(superadmin("rcp-tm-root"))
    for name, url in _role_routes(lab).items():
        assert root.post(url).status_code == 404, name  # the gate passed; the id is simply unknown
