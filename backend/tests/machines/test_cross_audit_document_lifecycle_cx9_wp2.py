"""CX9 WP2: real document byte validation, provider errors and deletion capacity."""
from io import BytesIO
from types import SimpleNamespace

import pytest
from botocore.exceptions import EndpointConnectionError
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.machines import storage
from apps.machines.models import MachineDocument
from apps.machines.models_type_setup import MachineTypeDocument
from apps.makerspaces.models import Makerspace
from tests.machines.route_support_cx11b_g2 import world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines, pytest.mark.area_machine_service]


def scenario(native, kind, monkeypatch, settings, *, size=10, data=b"%PDF-1.7\nx", failure=False):
    w = world(native)
    settings.MACHINE_DOC_MAX_BYTES = 10
    key = storage.machine_object_key(w.space.pk, "pdf")
    calls = []

    def head(**kwargs):
        calls.append(("head", kwargs["Key"]))
        if failure:
            raise EndpointConnectionError(endpoint_url="https://unavailable.example.test")
        return {"ContentLength": size}

    def get(**kwargs):
        calls.append(("get", kwargs["Key"]))
        return {"Body": BytesIO(data), "ContentType": "application/pdf"}

    monkeypatch.setattr(storage, "_client", lambda: SimpleNamespace(head_object=head, get_object=get))
    # Finalization is separately pinned by CX7's immutable-version promotion tests;
    # keep actual MIME/magic/size validation in this HTTP attachment test.
    monkeypatch.setattr(storage, "finalize_upload", lambda *args: size)
    # A refused upload has its staged object removed; the removal itself is pinned elsewhere.
    monkeypatch.setattr(storage, "delete_object", lambda staged: calls.append(("delete", staged)))
    if kind == "machine":
        url = reverse("admin-machine-documents", args=[w.machine.pk])
        body = {"object_key": key, "doc_type": "manual", "original_filename": "دليل.pdf"}
    else:
        url = reverse("machine-type-documents", args=[w.space.pk, w.machine_type.pk])
        body = {"object_key": key, "title": "دليل 🔧", "original_filename": "دليل.pdf"}
    return w, url, body, calls


def snapshot(space):
    return (Makerspace.objects.get(pk=space.pk).storage_bytes_used,
            list(MachineDocument.objects.order_by("pk").values()),
            list(MachineTypeDocument.objects.order_by("pk").values()),
            list(AuditLog.objects.order_by("pk").values()))


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("kind", ["machine", "type"])
@pytest.mark.parametrize("size,allowed", [(0, False), (10, True), (11, False)])
def test_document_http_enforces_empty_max_and_next_with_real_byte_validator(native, kind, size, allowed, monkeypatch, settings):
    w, url, body, _ = scenario(native, kind, monkeypatch, settings, size=size)
    before = snapshot(w.space)
    response = w.client.post(url, body, format="json")
    if not allowed:
        assert response.status_code == 400
        assert response.data["object_key"].code == "invalid"
        assert snapshot(w.space) == before
        return
    assert response_pair(response) == (201, None), response.data
    model = MachineDocument if kind == "machine" else MachineTypeDocument
    row = model.objects.get(pk=response.data["id"])
    assert (row.object_key, row.content_type, row.size_bytes, row.original_filename) == (
        body["object_key"], "application/pdf", 10, "دليل.pdf")
    assert Makerspace.objects.get(pk=w.space.pk).storage_bytes_used == before[0] + 10
    action = "machine.document_added" if kind == "machine" else "machine_type_document.added"
    assert AuditLog.objects.filter(makerspace=w.space, action=action).count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("kind", ["machine", "type"])
def test_document_mime_magic_mismatch_keeps_rows_capacity_and_audit(native, kind, monkeypatch, settings):
    w, url, body, _ = scenario(native, kind, monkeypatch, settings, data=b"<script>x</script>")
    before = snapshot(w.space)
    response = w.client.post(url, body, format="json")
    assert response.status_code == 400
    assert response.data["object_key"].code == "invalid_document"
    assert snapshot(w.space) == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("kind", ["machine", "type"])
def test_document_storage_outage_has_typed_503_and_no_attachment_or_quota_debt(native, kind, monkeypatch, settings):
    w, url, body, _ = scenario(native, kind, monkeypatch, settings, failure=True)
    before = snapshot(w.space)
    response = w.client.post(url, body, format="json")
    assert response_pair(response) == (503, "storage_unavailable")
    assert snapshot(w.space) == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("kind", ["machine", "type"])
def test_foreign_document_key_is_refused_before_storage_or_any_write(native, kind, monkeypatch, settings):
    w, url, body, calls = scenario(native, kind, monkeypatch, settings)
    body["object_key"] = storage.machine_object_key(w.other.pk, "pdf")
    before = snapshot(w.space)
    with no_domain_writes():
        response = w.client.post(url, body, format="json")
    assert response.status_code == 400
    assert response.data["object_key"].code == "invalid"
    assert calls == []
    assert snapshot(w.space) == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("kind", ["machine", "type"])
def test_confirmed_document_deletion_releases_capacity_once(native, kind, monkeypatch, settings, django_capture_on_commit_callbacks):
    w, url, body, _ = scenario(native, kind, monkeypatch, settings)
    attached = w.client.post(url, body, format="json")
    assert response_pair(attached) == (201, None)
    deleted = []
    monkeypatch.setattr(storage, "delete_object", deleted.append)
    args = [attached.data["id"]] if kind == "machine" else [w.space.pk, w.machine_type.pk, attached.data["id"]]
    name = "admin-machine-document-detail" if kind == "machine" else "machine-type-document-detail"
    with django_capture_on_commit_callbacks(execute=True):
        removed = w.client.delete(reverse(name, args=args))
    assert response_pair(removed) == (204, None)
    assert deleted == [body["object_key"]]
    assert Makerspace.objects.get(pk=w.space.pk).storage_bytes_used == 0
    action = "machine.document_removed" if kind == "machine" else "machine_type_document.removed"
    assert AuditLog.objects.filter(makerspace=w.space, action=action).count() == 1
    before = snapshot(w.space)
    with no_domain_writes():
        replay = w.client.delete(reverse(name, args=args))
    # Native binding cannot recover a tenant from a deleted machine document
    # (494/524); web lookup and explicitly tenant-addressed type routes conceal it.
    expected = (403, "permission_denied") if native and kind == "machine" else (404, "not_found")
    assert response_pair(replay) == expected
    assert snapshot(w.space) == before
    assert deleted == [body["object_key"]]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("kind", ["machine", "type"])
def test_failed_document_deletion_keeps_bytes_charged_and_metadata_until_retry(
        native, kind, monkeypatch, settings, django_capture_on_commit_callbacks):
    w, url, body, _ = scenario(native, kind, monkeypatch, settings)
    attached = w.client.post(url, body, format="json")
    assert response_pair(attached) == (201, None)
    args = [attached.data["id"]] if kind == "machine" else [w.space.pk, w.machine_type.pk, attached.data["id"]]
    name = "admin-machine-document-detail" if kind == "machine" else "machine-type-document-detail"
    delete_url = reverse(name, args=args)
    before = snapshot(w.space)
    # storage.delete_object returns False when confirmed deletion failed (567).
    monkeypatch.setattr(storage, "delete_object", lambda key: False)
    w.client.raise_request_exception = False
    with django_capture_on_commit_callbacks(execute=True):
        refused = w.client.delete(delete_url)
    assert response_pair(refused) == (503, "storage_unavailable")
    assert snapshot(w.space) == before
    deleted = []
    monkeypatch.setattr(storage, "delete_object", deleted.append)
    with django_capture_on_commit_callbacks(execute=True):
        removed = w.client.delete(delete_url)
    assert response_pair(removed) == (204, None)
    assert deleted == [body["object_key"]]
    assert Makerspace.objects.get(pk=w.space.pk).storage_bytes_used == 0
    action = "machine.document_removed" if kind == "machine" else "machine_type_document.removed"
    assert AuditLog.objects.filter(makerspace=w.space, action=action).count() == 1
