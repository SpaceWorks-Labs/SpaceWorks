"""GAP-MACH3B (decisions 1150/1169/1185): live and closed states of documents, technicians, subject schedules.

Closed here means a retired machine, an archived technician, a deactivated schedule or an expired opt-in link. Each
answers with the exact typed refusal (or the exact idempotent result) and writes nothing extra. The live effects of the
document routes are proven in `test_machine_upkeep_routes_cx11b_g3.py`, of the directory routes in
`test_directory_subject_routes_cx11b_g3.py`.
"""
from datetime import date, timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.maintenance import storage
from apps.maintenance.models import (
    MaintenanceLog, MaintenanceLogDocument, SubjectMaintenanceLog, SubjectMaintenanceSchedule, TechnicianContact,
    TechnicianDefault,
)
from apps.maintenance.repairs import optin, services_contacts
from apps.makerspaces.models import Makerspace
from tests.maintenance.l16_helpers import external, world
from tests.maintenance.route_support_cx11b_g3 import send
from tests.modules.switch_matrix_object_helpers import client_for, response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_machines]


def _audits(w, action):
    return AuditLog.objects.filter(makerspace=w.space, action=action).count()


def _document_world(monkeypatch, slug):
    w = world(slug)
    log = MaintenanceLog.objects.create(machine=w.machine, summary="Retained log", performed_by=w.manager)
    key = storage.log_document_object_key(w.space.pk, w.machine.pk, "pdf")
    doc = MaintenanceLogDocument.objects.create(log=log, object_key=key, size_bytes=87, uploaded_by=w.manager)
    Makerspace.objects.filter(pk=w.space.pk).update(storage_bytes_used=87)
    mocks = {name: Mock() for name in ("presigned_upload", "finalize_upload", "validate_log_document_object",
                                       "delete_object")}
    mocks["validate_log_document_object"].return_value = storage.LogDocumentValidationResult(87, "application/pdf")
    for name, mock in mocks.items():
        monkeypatch.setattr(storage, name, mock)
    return w, log, doc, mocks


# --- log documents ----------------------------------------------------------------------------------------------
def test_a_retired_machine_refuses_document_presign_finalize_and_delete_with_the_typed_409(monkeypatch):
    w, log, doc, mocks = _document_world(monkeypatch, "gm3b-doc-retired")
    w.machine.__class__.objects.filter(pk=w.machine.pk).update(is_active=False)
    client = client_for(w.manager, w.space, False)
    new_key = storage.log_document_object_key(w.space.pk, w.machine.pk, "pdf")
    presign = send(client, "admin-maintenance-log-document-presign", [log.pk], "post",
                   {"filename": "a.pdf", "content_type": "application/pdf"})
    finalize = send(client, "admin-maintenance-log-document-finalize", [log.pk], "post", {"object_key": new_key})
    delete = send(client, "admin-maintenance-log-document-detail", [doc.pk], "delete")
    assert [response_pair(r) for r in (presign, finalize, delete)] == [(409, "machine_retired")] * 3
    assert MaintenanceLogDocument.objects.filter(log=log).count() == 1
    assert Makerspace.objects.get(pk=w.space.pk).storage_bytes_used == 87
    assert all(mock.call_count == 0 for mock in mocks.values())
    assert _audits(w, "maintenance.document_added") == _audits(w, "maintenance.document_deleted") == 0


def test_finalizing_an_object_key_that_is_already_attached_is_a_typed_400_and_adds_nothing(monkeypatch):
    w, log, doc, mocks = _document_world(monkeypatch, "gm3b-doc-attached")
    client = client_for(w.manager, w.space, False)
    refused = send(client, "admin-maintenance-log-document-finalize", [log.pk], "post", {"object_key": doc.object_key})
    assert refused.status_code == 400 and "object_key" in refused.data
    assert MaintenanceLogDocument.objects.filter(log=log).count() == 1
    assert Makerspace.objects.get(pk=w.space.pk).storage_bytes_used == 87
    assert mocks["finalize_upload"].call_count == 0
    assert _audits(w, "maintenance.document_added") == 0


def test_deleting_a_document_twice_is_204_then_the_404_a_missing_id_gets(monkeypatch):
    w, _log, doc, mocks = _document_world(monkeypatch, "gm3b-doc-twice")
    client = client_for(w.manager, w.space, False)
    assert send(client, "admin-maintenance-log-document-detail", [doc.pk], "delete").status_code == 204
    again = send(client, "admin-maintenance-log-document-detail", [doc.pk], "delete")
    assert response_pair(again) == (404, "not_found")
    assert mocks["delete_object"].call_count == 1
    assert _audits(w, "maintenance.document_deleted") == 1
    assert Makerspace.objects.get(pk=w.space.pk).storage_bytes_used == 0


# --- technicians ------------------------------------------------------------------------------------------------
def test_creating_technicians_live_writes_one_row_and_one_audit_and_a_duplicate_person_is_the_typed_400():
    w = world("gm3b-tech-create")
    client = client_for(w.manager, w.space, False)
    created = send(client, "admin-technicians", [w.space.pk], "post", {"name": "Ravi", "email": "r@example.test"})
    assert created.status_code == 201 and created.data["kind"] == "external"
    person = send(client, "admin-technicians", [w.space.pk], "post", {"person_id": w.tech.pk})
    assert person.status_code == 201 and person.data["kind"] == "in_house" and person.data["name"]
    again = send(client, "admin-technicians", [w.space.pk], "post", {"person_id": w.tech.pk})
    assert again.status_code == 400 and "person_id" in again.data
    assert TechnicianContact.objects.filter(makerspace=w.space).count() == 2
    assert _audits(w, "technician.created") == 2


def test_an_archived_technician_cannot_get_an_opt_in_link_and_a_new_link_replaces_the_old_one(monkeypatch):
    monkeypatch.setattr("apps.maintenance.repairs.optin._email_link", lambda *a: True)
    w = world("gm3b-optin-link")
    row = external(w)
    client = client_for(w.manager, w.space, False)
    first = send(client, "admin-technician-opt-in-link", [row.pk], "post")
    second = send(client, "admin-technician-opt-in-link", [row.pk], "post")
    assert (first.status_code, second.status_code) == (201, 201)
    old, new = (r.data["telegram_start"].split()[-1] for r in (first, second))
    assert APIClient().get(f"/api/v1/public/technician-opt-in/{new}").status_code == 200
    stale = APIClient().get(f"/api/v1/public/technician-opt-in/{old}")
    assert (stale.status_code, stale.data["code"]) == (404, "opt_in_invalid")
    send(client, "admin-technician-detail", [row.pk], "delete")
    before = TechnicianContact.objects.get(pk=row.pk).opt_in_digest
    refused = send(client, "admin-technician-opt-in-link", [row.pk], "post")
    assert refused.status_code == 400
    assert TechnicianContact.objects.get(pk=row.pk).opt_in_digest == before
    assert _audits(w, "technician.opt_in_link_created") == 2


@pytest.mark.parametrize("state", ["expired", "archived", "accepted_twice"])
def test_the_public_opt_in_refuses_an_expired_or_archived_link_and_a_repeat_accept_keeps_one_consent(state):
    w = world("gm3b-optin-public-" + state)
    token = "gm3b-token-" + state
    row = external(w, opt_in_digest=optin.digest(token), opt_in_expires_at=timezone.now() + timedelta(days=7))
    url = f"/api/v1/public/technician-opt-in/{token}"
    if state == "expired":
        TechnicianContact.objects.filter(pk=row.pk).update(opt_in_expires_at=timezone.now() - timedelta(minutes=1))
    if state == "archived":
        TechnicianContact.objects.filter(pk=row.pk).update(is_archived=True)
    response = APIClient().post(url, {"channels": ["sms"]}, format="json")
    after = TechnicianContact.objects.get(pk=row.pk)
    if state == "accepted_twice":
        assert response.status_code == 200
        first_stamp = after.sms_opted_in_at
        again = APIClient().post(url, {"channels": ["sms"]}, format="json")
        assert again.status_code == 200 and again.data["consent"]["sms"] is True
        assert first_stamp is not None
        assert TechnicianContact.objects.get(pk=row.pk).channels.count("sms") == 1
        assert _audits(w, "technician.opted_in") == 1  # the repeat changes nothing, so it is not written down twice
    else:
        assert (response.status_code, response.data["code"]) == (404, "opt_in_invalid")
        assert after.sms_opted_in_at is None and _audits(w, "technician.opted_in") == 0


def test_withdrawing_consent_works_on_an_archived_technician_and_clears_only_that_channel():
    w = world("gm3b-consent-archived")
    now = timezone.now()
    row = external(w, sms_opted_in_at=now, whatsapp_opted_in_at=now)
    client = client_for(w.manager, w.space, False)
    send(client, "admin-technician-detail", [row.pk], "delete")
    response = send(client, "admin-technician-consent", [row.pk], "post", {"channel": "sms"})
    assert response.status_code == 200
    after = TechnicianContact.objects.get(pk=row.pk)
    assert (after.sms_opted_in_at, after.whatsapp_opted_in_at is not None, after.is_archived) == (None, True, True)
    assert _audits(w, "technician.consent_withdrawn") == 1
    bad = send(client, "admin-technician-consent", [row.pk], "post", {"channel": "email"})
    assert bad.status_code == 400 and TechnicianContact.objects.get(pk=row.pk).whatsapp_opted_in_at is not None


def test_technician_defaults_add_idempotently_remove_and_an_archived_contact_is_stored_but_never_pre_ticked():
    w = world("gm3b-defaults")
    row = external(w)
    client = client_for(w.manager, w.space, False)
    body = {"area": "machines", "contact_id": row.pk, "machine_type_id": w.kind.pk}
    for _ in range(2):
        assert send(client, "admin-technician-defaults", [w.space.pk], "post", body).status_code == 200
    assert TechnicianDefault.objects.filter(makerspace=w.space, contact=row).count() == 1
    removed = client.post(f"/api/v1/admin/makerspaces/{w.space.pk}/technician-defaults?remove=1", body, format="json")
    assert removed.status_code == 200 and not TechnicianDefault.objects.filter(contact=row).exists()
    services_contacts.archive_contact(w.manager, row)
    assert send(client, "admin-technician-defaults", [w.space.pk], "post", body).status_code == 200
    stored = TechnicianDefault.objects.get(contact=row)
    assert stored.contact.is_archived is True
    assert stored.makerspace_id == w.space.pk


# --- item / room schedules --------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind,target", [("inventory_product", "product"), ("bookable_space", "room")])
def test_creating_a_subject_schedule_is_201_with_one_audit_and_an_inactive_one_cannot_be_run(kind, target):
    w = world("gm3b-subject-" + target)
    subject = getattr(w, target)
    client = client_for(w.manager, w.space, False)
    body = {"subject_type": kind, "subject_id": subject.pk, "description": "Check tools", "interval_days": 14,
            "next_due": "2099-01-01"}
    created = send(client, "admin-subject-maintenance", [w.space.pk], "post", body)
    assert created.status_code == 201 and created.data["is_active"] is True
    row = SubjectMaintenanceSchedule.objects.get(pk=created.data["id"])
    assert (row.makerspace_id, row.subject_type, row.interval_days, row.next_due) == (
        w.space.pk, kind, 14, date(2099, 1, 1))
    assert _audits(w, "maintenance.subject_schedule_created") == 1
    SubjectMaintenanceSchedule.objects.filter(pk=row.pk).update(is_active=False)
    refused = send(client, "admin-subject-maintenance-run", [row.pk], "post", {"summary": "Checked"})
    assert refused.status_code == 400 and "schedule" in refused.data
    assert not SubjectMaintenanceLog.objects.filter(schedule=row).exists()
    assert SubjectMaintenanceSchedule.objects.get(pk=row.pk).next_due == date(2099, 1, 1)
    assert _audits(w, "maintenance.subject_logged") == 0


# --- staff repair-step photo presign ---------------------------------------------------------------------------
def test_a_staff_photo_presign_is_bound_to_the_uploader_writes_no_row_and_a_plain_member_is_refused(monkeypatch):
    from django.core import signing
    from apps.maintenance.models import IssuePhoto
    from apps.maintenance.repairs import photos, storage as photo_storage
    from tests.return_helpers import make_member
    uploads = []

    def presign(object_key, content_type, **kwargs):
        uploads.append((object_key, content_type))
        return {"url": "https://storage.example.test/" + photo_storage.staging_key(object_key), "method": "PUT"}
    monkeypatch.setattr(photo_storage, "presign", presign)
    w = world("gm3b-photo")
    url = f"/api/v1/admin/makerspaces/{w.space.pk}/issues/photos"
    response = client_for(w.manager, w.space, False).post(url, {"content_type": "image/jpeg"}, format="json")
    assert response.status_code == 201
    grant = signing.loads(response.data["photo_token"], salt=photos.SALT, max_age=photos.MAX_AGE)
    assert (grant["m"], grant["o"]) == (w.space.pk, photos.owner_for_user(w.manager))
    assert uploads == [(grant["k"], "image/jpeg")] and not IssuePhoto.objects.filter(issue__makerspace=w.space).exists()
    member = make_member("gm3b-photo-member", w.space, membership_role="member")
    refused = client_for(member, w.space, False).post(url, {"content_type": "image/jpeg"}, format="json")
    assert response_pair(refused) == (403, "permission_denied") and len(uploads) == 1  # own space: staff-only route
    from tests.maintenance.route_support_cx11b_g3 import foreign_client
    outsider = foreign_client(False).post(url, {"content_type": "image/jpeg"}, format="json")
    missing = client_for(w.manager, w.space, False).post(url.replace(str(w.space.pk), "999999999"),
                                                          {"content_type": "image/jpeg"}, format="json")
    assert response_pair(outsider) == (404, "not_found") == response_pair(missing) and len(uploads) == 1
