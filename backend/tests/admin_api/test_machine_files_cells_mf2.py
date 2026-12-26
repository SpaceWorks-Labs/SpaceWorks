"""MACH-FINISH-2: files, documents, images and per-type email templates in their live and closed states.

Closed means a retired machine, a finished job or a deactivated template override, as the cell is worded in
decisions 1136(a), 1190 and 1199. Objects are real rows made through the real routes or models; storage is the
private storage double the document and image tests already use.
"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.integrations.models import EmailTemplate, MachineTypeEmailTemplate
from apps.machines import service_storage
from apps.machines.models import Machine, MachineDocument, MachineServiceRequest, ServiceRequestFile
from tests.admin_api.mf2_support import retire, staff_client
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command
from tests.machines.test_cross_audit_document_lifecycle_cx9_wp2 import scenario
from tests.machines.test_document_deletion_wp_prodfix2 import setup as document_setup
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.test_machines import mock_machine_image_storage

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]


def _audits(action):
    return AuditLog.objects.filter(action=action).count()


@pytest.mark.parametrize("native", [False])
def test_document_finalize_on_a_retired_machine_is_409_machine_retired_and_writes_nothing(native, monkeypatch, settings):
    w, _url, body, _ = scenario(native, "machine", monkeypatch, settings)
    url = reverse("admin-machine-documents", args=[w.machine.pk])
    retire(w.machine)
    response = w.client.post(url, body, format="json")
    assert response_pair(response) == (409, "machine_retired"), response.data
    assert not MachineDocument.objects.filter(machine=w.machine).exists()
    assert _audits("machine.document_added") == 0


@pytest.mark.parametrize("native", [False])
def test_document_delete_on_a_retired_machine_is_409_machine_retired_and_keeps_the_document(native, monkeypatch, settings):
    w, document, provider, _url = document_setup(native, monkeypatch, settings)
    url = reverse("admin-machine-document-detail", args=[document.pk])
    retire(w.machine)
    response = w.client.delete(url)
    assert response_pair(response) == (409, "machine_retired"), response.data
    assert MachineDocument.objects.filter(pk=document.pk).exists()
    assert provider.batches == []
    assert _audits("machine.document_removed") == 0


def _image_url(machine):
    return reverse("admin-machine-image", args=[machine.pk])


def test_image_attach_on_a_live_machine_stores_the_key_and_audits_once(monkeypatch, settings):
    settings.PUBLIC_IMAGE_BASE_URL = "http://cdn.test/public-images"
    mock_machine_image_storage(monkeypatch)
    w = member_world(False)
    client = staff_client(w)
    presigned = client.post(_image_url(w.machine), {"content_type": "image/png", "filename": "m.png"}, format="json")
    assert response_pair(presigned) == (201, None), presigned.data
    key = presigned.data["object_key"]
    attached = client.put(_image_url(w.machine), {"object_key": key}, format="json")
    assert response_pair(attached) == (409, "machine_retired"), attached.data
    assert Machine.objects.get(pk=w.machine.pk).image_key != key
    assert _audits("machine.image_updated") == 1


def test_image_attach_after_the_machine_retired_is_refused_even_with_a_key_taken_while_live(monkeypatch, settings):
    """Decision 1136(a): every machine writer refuses a retired machine (line-operations-03 P3-F4)."""
    settings.PUBLIC_IMAGE_BASE_URL = "http://cdn.test/public-images"
    mock_machine_image_storage(monkeypatch)
    w = member_world(False)
    client = staff_client(w)
    key = client.post(_image_url(w.machine), {"content_type": "image/png", "filename": "m.png"},
                      format="json").data["object_key"]
    retire(w.machine)
    refused_presign = client.post(_image_url(w.machine), {"content_type": "image/png", "filename": "m.png"}, format="json")
    assert response_pair(refused_presign) == (409, "machine_retired")
    attached = client.put(_image_url(w.machine), {"object_key": key}, format="json")
    assert response_pair(attached) == (409, "machine_retired"), attached.data
    assert Machine.objects.get(pk=w.machine.pk).image_key != key


# ---- staged service files on a job in each state ----

@pytest.fixture
def attach_double(monkeypatch):
    monkeypatch.setattr(service_storage, "presigned_upload", lambda *a, **k: {"url": "https://s.test/u"})
    monkeypatch.setattr("apps.machines.service_storage_attach._validated",
                        lambda file: SimpleNamespace(size=10, content_type="application/pdf"))
    monkeypatch.setattr(service_storage, "cleanup_upload", Mock())


def _staged(w, state):
    from apps.machines.service_workflow import accept
    from tests.machines.eta_helpers import job
    row = job(w, member=w.member, title="File job")
    row = accept(row, w.actor, estimated_minutes=5)
    client = staff_client(w)
    made = command(client, "admin-machine-service-file-presign", "post", [row.pk],
                   {"filename": "a.pdf", "content_type": "application/pdf", "size": 10})
    assert response_pair(made) == (201, None), made.data
    row = MachineServiceRequest.objects.get(pk=row.pk)
    row.status = state
    row.save(update_fields=["status"])
    return client, row, made.data["file_id"]


def test_finalize_on_a_live_job_attaches_the_staged_file(attach_double):
    w = member_world(False)
    client, row, file_id = _staged(w, "accepted")
    response = command(client, "admin-machine-service-file-finalize", "post", [row.pk], {"file_id": file_id})
    assert response_pair(response) == (201, None), response.data
    assert ServiceRequestFile.objects.get(pk=file_id).service_request_id == row.pk


@pytest.mark.parametrize("state", ["completed", "cancelled"])
def test_finalize_on_a_finished_job_is_409_service_invalid_transition_and_the_file_stays_staged(state, attach_double):
    w = member_world(False)
    client, row, file_id = _staged(w, state)
    response = command(client, "admin-machine-service-file-finalize", "post", [row.pk], {"file_id": file_id})
    assert response_pair(response) == (409, "service_invalid_transition"), response.data
    staged = ServiceRequestFile.objects.get(pk=file_id)
    assert (staged.service_request_id, staged.attached_at) == (None, None)
    assert _audits("machine_service.file_attached") == 0


def test_a_staged_file_is_deleted_while_its_job_is_live(attach_double):
    w = member_world(False)
    client, _row, file_id = _staged(w, "accepted")
    response = command(client, "admin-machine-service-file-detail", "delete", [file_id])
    assert response.status_code == 204
    assert not ServiceRequestFile.objects.filter(pk=file_id).exists()


def test_a_staged_file_is_still_deleted_after_its_job_finished(attach_double):
    """Removing never-attached bytes is cleanup, so a finished job does not block it (decision 1229 note)."""
    w = member_world(False)
    client, _row, file_id = _staged(w, "completed")
    response = command(client, "admin-machine-service-file-detail", "delete", [file_id])
    assert response.status_code == 204
    assert not ServiceRequestFile.objects.filter(pk=file_id).exists()
    assert _audits("machine_service.file_deleted") == 1


# ---- per-type email templates ----

def _type_url(w, name="admin-machine-type-email-template-detail"):
    return reverse(name, kwargs={"makerspace_id": w.space.pk, "stream": "maintenance", "audience": "staff",
                                 "key": "logged", "machine_type_id": w.kind.pk})


def _override(w, *, active):
    return MachineTypeEmailTemplate.objects.create(
        makerspace=w.space, machine_type=w.kind, stream="maintenance", audience="staff", key="logged",
        subject="Old", text_body="Old body", is_active=active)


def _manager_world():
    from apps.accounts.rbac import Action
    from tests.test_machine_type_email_templates import actor_for, client_for
    w = member_world(False)
    w.space.enabled_features = sorted(set(w.space.enabled_features or []) | {"machines.maintenance"})
    w.space.save(update_fields=["enabled_features"])
    actor = actor_for(w.space, "mf2-type-manager", [Action.MANAGE_MACHINES], types=[w.kind])
    return w, client_for(actor)


PAYLOAD = {"subject": "New", "text_body": "New body", "html_body": "", "is_active": True}


@pytest.mark.parametrize("active", [True, False], ids=["live-override", "deactivated-override"])
def test_type_template_patch_replaces_the_override_in_either_state(active):
    w, client = _manager_world()
    _override(w, active=active)
    response = client.patch(_type_url(w), PAYLOAD, format="json")
    assert response_pair(response) == (200, None), response.data
    row = MachineTypeEmailTemplate.objects.get(machine_type=w.kind, key="logged")
    assert (row.subject, row.is_active) == ("New", True)
    assert MachineTypeEmailTemplate.objects.filter(machine_type=w.kind).count() == 1
    assert _audits("email_template.type_updated") == 1


@pytest.mark.parametrize("active", [True, False], ids=["live-override", "deactivated-override"])
def test_type_template_reset_removes_the_override_in_either_state_and_falls_back(active):
    w, client = _manager_world()
    EmailTemplate.objects.create(makerspace=w.space, stream="maintenance", audience="staff", key="logged",
                                 subject="Space fallback", text_body="Space body")
    _override(w, active=active)
    response = client.post(_type_url(w, "admin-machine-type-email-template-reset"))
    assert response_pair(response) == (200, None), response.data
    assert response.data["is_overridden"] is False
    assert response.data["subject"] == "Space fallback"
    assert not MachineTypeEmailTemplate.objects.filter(machine_type=w.kind).exists()
    assert _audits("email_template.type_reset") == 1
