"""Staff console API contracts used by the machine, kiosk and settings screens."""

from datetime import timedelta
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from botocore.config import Config
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.accounts import reauthentication
from apps.accounts.models import User
from apps.accounts.pii_presentation import MASK
from apps.audit.models import AuditLog
from apps.evidence.models import EvidencePhoto, EvidenceRetentionPolicy, EvidenceUploadFinalization
from apps.machines import access_grants_services, service_storage, storage as machine_storage
from apps.machines.models import MachineAccessGrant, MachineDocument, ServiceRequestFile
from apps.maintenance import storage as maintenance_storage
from apps.maintenance.models import MaintenanceLog, MaintenanceLogDocument, TechnicianContact
from apps.makerspaces.models import InvitationRequest, MakerspaceMembership, MakerspaceRole, MembershipRequest
from apps.makerspaces.models_station_leases import StationOperatorLease
from tests.accounts.account_factories import make_staff
from tests.accounts.test_reauthentication import PASSWORD, request as reauth_request
from tests.hardware_requests.test_kiosk_online import HEADERS, command, kiosk_space, leased, make_staff as make_kiosk_staff
from tests.hardware_requests.test_kiosk_online import kiosk_settings  # noqa: F401 - test fixture
from tests.machines.certification_helpers import _member
from tests.machines.eta_helpers import job, world as service_world
from tests.maintenance.l16_helpers import world as maintenance_world
from tests.parity_0120.machine_access.helpers import world as access_world
from tests.return_helpers import authenticated_client, make_member, make_space


pytestmark = pytest.mark.django_db


def _assert_field_error(response, field, code):
    assert response.status_code == 400, response.data
    error = response.data[field]
    if isinstance(error, list):
        assert [item.code for item in error] == [code]
    else:
        assert error.code == code


def test_evidence_retention_preview_counts_the_draft_window_without_saving(settings):
    settings.EVIDENCE_OBJECT_RETENTION_DAYS = 365
    space, foreign = make_space("fx-r-retention"), make_space("fx-r-retention-foreign")
    manager = make_member("fx-r-retention-manager", space)
    policy = EvidenceRetentionPolicy.objects.create(makerspace=space, object_retention_days=180)
    now = timezone.now()
    for tenant, age, size in ((space, 60, 100), (space, 100, 200), (space, 10, 400), (foreign, 100, 800)):
        with patch("django.utils.timezone.now", return_value=now - timedelta(days=age)):
            photo = EvidencePhoto.objects.create(
                makerspace=tenant, evidence_type="issue", object_key=f"fx-r/{tenant.pk}/{age}.jpg",
                content_type="image/jpeg", size_bytes=size, uploaded_by=manager,
            )
        if tenant == space and age == 100:
            EvidenceUploadFinalization.objects.create(evidence=photo, status="finalized", size_bytes=250)
    url = reverse("evidence_admin:evidence-retention-preview", kwargs={"makerspace_id": space.pk})
    client = authenticated_client(manager)

    stored = client.post(url, {}, format="json")
    assert (stored.status_code, stored.data["policy_days"], stored.data["object_candidates"]) == (200, 180, 0)
    draft = client.post(url, {"object_retention_days": 30, "limit": 1}, format="json")
    assert draft.status_code == 200, draft.data
    assert (draft.data["policy_days"], draft.data["object_candidates"], draft.data["candidate_bytes"]) == (30, 2, 350)
    assert draft.data["has_more"] is True
    _assert_field_error(client.post(url, {"object_retention_days": 29}, format="json"), "object_retention_days", "min_value")
    _assert_field_error(client.post(url, {"object_retention_days": 3651}, format="json"), "object_retention_days", "max_value")
    policy.refresh_from_db()
    assert policy.object_retention_days == 180
    assert not AuditLog.objects.filter(makerspace=space, action="evidence.retention_policy_updated").exists()


@pytest.mark.parametrize("route", ["admin-machine-document-presign", "admin-machine-documents"])
def test_machine_document_refuses_an_unknown_type_before_storage(monkeypatch, route):
    w = service_world("fx-r-document-type")
    machine = w.machines[0]
    presign, finalize = Mock(), Mock()
    monkeypatch.setattr(machine_storage, "presigned_upload", presign)
    monkeypatch.setattr(machine_storage, "finalize_upload", finalize)
    body = {"doc_type": "datasheet"}
    if route == "admin-machine-document-presign":
        body.update(filename="guide.pdf", content_type="application/pdf")
    else:
        body.update(object_key=f"machines/{w.space.pk}/unused.pdf", original_filename="guide.pdf")

    response = authenticated_client(w.staff).post(reverse(route, args=[machine.pk]), body, format="json")

    _assert_field_error(response, "doc_type", "invalid_choice")
    presign.assert_not_called()
    finalize.assert_not_called()
    assert not machine.documents.exists()


@pytest.mark.parametrize("maintenance", [False, True], ids=["machine-manual", "maintenance-log"])
def test_document_url_signs_an_attachment_filename_with_its_extension(monkeypatch, maintenance):
    w = maintenance_world("fx-r-document-download")
    signer = boto3.client(
        "s3", region_name="us-east-1", endpoint_url="https://storage.example.test",
        aws_access_key_id="signer", aws_secret_access_key="test-signing-key",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    if maintenance:
        log = MaintenanceLog.objects.create(machine=w.machine, summary="Inspection", performed_by=w.manager)
        document = MaintenanceLogDocument.objects.create(
            log=log, object_key=maintenance_storage.log_document_object_key(w.space.pk, w.machine.pk, "pdf"),
            size_bytes=87, uploaded_by=w.manager,
        )
        route = "admin-maintenance-log-document-url"
        disposition = f'attachment; filename="maintenance-log-{log.pk}-doc-{document.pk}.pdf"'
        monkeypatch.setattr(maintenance_storage, "_public_client", lambda: signer)
    else:
        document = MachineDocument.objects.create(
            machine=w.machine, object_key=machine_storage.machine_object_key(w.space.pk, "pdf"),
            original_filename="manuals\\Guide caf\u00e9.pdf", doc_type=MachineDocument.DocType.MANUAL,
            content_type="application/pdf", size_bytes=100, uploaded_by=w.manager,
        )
        route = "admin-machine-document-url"
        disposition = "attachment; filename*=utf-8''Guide%20caf%C3%A9.pdf"
        monkeypatch.setattr(machine_storage, "_public_client", lambda: signer)

    response = authenticated_client(w.manager).get(reverse(route, args=[document.pk]))

    assert response.status_code == 200, response.data
    url = urlsplit(response.data["url"])
    query = parse_qs(url.query)
    assert url.path.endswith(f"/{document.object_key}")
    assert query["X-Amz-Signature"]
    assert query["response-content-disposition"] == [disposition]


@pytest.mark.parametrize("masked_fields", [{"telegram_handle": MASK}, {"email": MASK, "phone": MASK}])
def test_technician_notes_save_without_writing_contact_masks(masked_fields):
    w = maintenance_world("fx-r-tech")
    contact = TechnicianContact.objects.create(
        makerspace=w.space, kind="external", name="Technician", email="tech@example.test",
        phone="+15550123456", telegram_handle="real_handle",
    )

    response = authenticated_client(w.manager).patch(
        reverse("admin-technician-detail", args=[contact.pk]), {"notes": "Evenings", **masked_fields}, format="json",
    )

    assert response.status_code == 200, response.data
    contact.refresh_from_db()
    assert (contact.notes, contact.email, contact.phone, contact.telegram_handle) == (
        "Evenings", "tech@example.test", "+15550123456", "real_handle",
    )
    assert AuditLog.objects.get(makerspace=w.space, action="technician.updated").meta["fields"] == ["notes"]


def test_bulk_grant_maps_admitted_failures_without_disclosing_other_memberships(monkeypatch):
    w = access_world("fx-r-grant")
    denied, denied_membership = _member(w.space, "fx-r-grant-denied")
    other = access_world("fx-r-grant-away")
    missing = other.member.pk + 10**6
    real_grant = access_grants_services.grant_access

    def grant_one(actor, space, member, **kwargs):
        if member == denied:
            raise PermissionDenied("Grant was refused for this member.")
        return real_grant(actor, space, member, **kwargs)

    monkeypatch.setattr(access_grants_services, "grant_access", grant_one)
    response = authenticated_client(w.boss).post(
        reverse("admin-machine-access", args=[w.space.pk]),
        {"membership_ids": [w.membership.pk, denied_membership.pk],
         "member_ids": [other.member.pk, missing], "machine_id": w.laser.pk}, format="json",
    )

    assert response.status_code == 201, response.data
    assert [item["member"] for item in response.data["granted"]] == [w.member.pk]
    assert response.data["failed"] == [
        {"member_id": denied.pk, "membership_id": denied_membership.pk, "detail": "Grant was refused for this member."},
        {"member_id": other.member.pk, "detail": "An active member of this makerspace is required."},
        {"member_id": missing, "detail": "An active member of this makerspace is required."},
    ]
    assert list(MachineAccessGrant.objects.filter(makerspace=w.space).values_list("member_id", flat=True)) == [w.member.pk]


def test_only_the_bound_operator_is_told_a_kiosk_lease_expired():
    space = kiosk_space("fx-r-lease")
    actor = make_kiosk_staff(space)
    client, token, headers, station = leased(space, actor)
    assert "HTTP_X_KIOSK_OPERATOR_LEASE" in headers
    StationOperatorLease.objects.filter(station_id=station["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))

    def resolve_qr(request_headers):
        return command(client, token, request_headers, "resolve_qr", {"payload": "unresolved"})

    expired = resolve_qr(headers)
    assert (expired.status_code, expired.data["code"]) == (409, "lease_expired")

    missing = resolve_qr(HEADERS)
    invalid = resolve_qr({**headers, "HTTP_X_KIOSK_OPERATOR_LEASE": "tampered"})
    client.force_authenticate(make_kiosk_staff(space, username="different-operator"))
    wrong_actor = resolve_qr(headers)
    other_session = APIClient()
    started = other_session.post(reverse("kiosk-station-session", args=[token]), {"pin": station["pin"]},
                                 format="json", **HEADERS)
    assert started.status_code == 201, started.data
    other_session.force_authenticate(actor)
    wrong_session = command(other_session, token, headers, "resolve_qr", {"payload": "unresolved"})
    for refused in (missing, invalid, wrong_actor, wrong_session):
        assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
        assert refused.data == missing.data

    client.force_authenticate(actor)
    StationOperatorLease.objects.filter(station_id=station["id"]).update(revoked_at=timezone.now())
    revoked = resolve_qr(headers)
    assert (revoked.status_code, revoked.data["code"]) == (403, "permission_denied")
    assert revoked.data == missing.data


def test_staff_job_extensions_match_its_queue_or_machine_upload_policy(settings, monkeypatch):
    settings.PRINT_ALLOWED_MODEL_EXT = ["stl"]
    settings.PRINT_ALLOWED_SCREENSHOT_EXT = ["png"]
    settings.MACHINE_DOC_ALLOWED_EXT = ["pdf"]
    w = service_world("fx-r-attachment-policy")
    w.kind.capability_config = {"service_file_policy": {"name": "printer", "version": 1}}
    w.kind.save(update_fields=["capability_config"])
    queued, bucketed = job(w, "Queue CAD job"), job(w, "Machine manual job", target=w.machines[0])
    client = authenticated_client(w.staff)
    presign = Mock()
    monkeypatch.setattr(service_storage, "presigned_upload", presign)

    board = client.get(reverse("admin-machine-job-board", args=[w.space.pk]), {"machine_type_id": w.kind.pk})
    assert board.status_code == 200, board.data
    assert {row["id"]: row["accepted_extensions"] for row in board.data["review"]} == {
        queued.pk: ["png", "stl"], bucketed.pk: ["pdf"],
    }
    for row, filename, mime in ((queued, "manual.pdf", "application/pdf"), (bucketed, "model.stl", "model/stl")):
        rejected = client.post(reverse("admin-machine-service-file-presign", args=[row.pk]),
                               {"filename": filename, "content_type": mime}, format="json")
        assert rejected.status_code == 400, rejected.data
        assert rejected.data["filename"].code == "invalid_attachment"

    presign.assert_not_called()
    assert not ServiceRequestFile.objects.filter(makerspace=w.space).exists()


def test_forced_password_change_revokes_the_access_and_refresh_credentials(settings):
    origin = "http://localhost:5000"
    settings.CORS_ALLOWED_ORIGINS = [origin]
    username = "fx-r-forced-password"
    password = "Initial password 492!"
    new_password = "Long replacement password 738!"
    user = User.objects.create_user(username=username, password=password, access_status="active", must_change_password=True)
    client = APIClient()
    login = client.post("/api/v1/auth/login", {"username": username, "password": password}, format="json")
    assert login.status_code == 200, login.data
    assert login.data["user"]["must_change_password"] is True
    assert login.cookies["refresh_token"].value
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

    changed = client.post("/api/v1/auth/change-password", {"current_password": password, "new_password": new_password}, format="json")

    assert (changed.status_code, changed.data) == (200, {"detail": "Password updated."})
    user.refresh_from_db()
    assert user.check_password(new_password) and not user.must_change_password
    access = client.get("/api/v1/auth/me")
    assert (access.status_code, access.data["code"]) == (401, "authentication_failed")
    client.credentials()
    refresh = client.post("/api/v1/auth/refresh", HTTP_X_REFRESH_CSRF="1", HTTP_ORIGIN=origin)
    assert (refresh.status_code, refresh.data["code"]) == (401, "token_not_valid")


@pytest.mark.parametrize("invite", [True, False], ids=["invitation-request", "member-application"])
def test_membership_decisions_admit_member_role_and_refuse_staff_roles(monkeypatch, invite):
    monkeypatch.setattr("apps.integrations.email.send_makerspace_email", lambda *args, **kwargs: None)
    space = make_space("fx-r-member-decision")
    space.enabled_modules = sorted({*space.enabled_modules, "membership", "member_accounts"})
    space.save(update_fields=["enabled_modules"])
    manager = make_staff(space, username="fx-r-member-decision-manager", password=PASSWORD)
    member_role = MakerspaceRole.objects.get(makerspace=space, slug="member")
    staff_role = MakerspaceRole.objects.get(makerspace=space, slug="inventory_manager")
    client = authenticated_client(manager)
    if invite:
        row = InvitationRequest.objects.create(makerspace=space, name="Visitor", email="visitor@example.test")
        url = reverse("admin-invitation-request-invite", args=[row.pk])
    else:
        applicant = User.objects.create_user(username="fx-r-applicant", email="applicant@example.test", access_status="active")
        row = MembershipRequest.objects.create(
            makerspace=space, user=applicant, kind=MembershipRequest.Kind.REQUEST, state=MembershipRequest.State.REQUESTED,
        )
        url = reverse("admin-membership-request-approve", args=[row.pk])
        proof = reauth_request(manager)
        reauthentication.verify(proof, password=PASSWORD)
        client.force_authenticate(manager, token=proof.auth)

    _assert_field_error(client.post(url, {"role_id": staff_role.pk}, format="json"), "role_id", "invalid")
    row.refresh_from_db()
    if invite:
        assert row.status == InvitationRequest.Status.PENDING
    else:
        assert row.state == MembershipRequest.State.REQUESTED
    result = client.post(url, {"role_id": member_role.pk}, format="json")
    assert result.status_code == 200, result.data
    if invite:
        assert result.data["status"] == "invited"
        assert MembershipRequest.objects.get(makerspace=space, invite_email=row.email).assigned_role_id == member_role.pk
    else:
        membership = MakerspaceMembership.objects.get(makerspace=space, user=applicant)
        assert (membership.status, membership.assigned_role_id) == ("active", member_role.pk)
