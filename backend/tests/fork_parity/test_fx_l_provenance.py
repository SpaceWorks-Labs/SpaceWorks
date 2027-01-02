import json

import pytest
from django.contrib.admin import AdminSite
from django.test import RequestFactory
from django.urls import reverse
from rest_framework.test import APIClient
from types import SimpleNamespace

from apps.audit.services import record
from apps.audit.models import AuditLog
from apps.data_export.reference_provenance import ReferenceProvenanceWriter
from apps.integrations.models_destinations import NotificationDestination
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.return_helpers import make_space
from tests.tenant_migration.source_gate_helpers import make_actor


@pytest.mark.django_db
def test_deleted_destination_audit_is_preserved_as_source_provenance(tmp_path):
    space = make_space("export-audit-destination")
    destination = NotificationDestination.objects.create(
        makerspace=space, channel="telegram", label="Room", telegram_chat_id="-100123",
    )
    created = record(
        None, "notification.destination_created", makerspace=space, target=destination,
    )
    writer = ReferenceProvenanceWriter(tmp_path, space.pk)
    try:
        writer.prepare_rows("audit.AuditLog", [created])
        assert writer.project(created, "target_id", created.target_id) == created.target_id

        original_id = str(destination.pk)
        destination.delete()
        writer.prepare_rows("audit.AuditLog", [created])
        assert writer.project(created, "target_id", created.target_id) == ""
        assert writer.project(created, "target_type", created.target_type) == ""
    finally:
        writer.close()
    provenance = json.loads(writer.path.read_text())
    assert provenance["detail"]["source_target_id"] == original_id
    assert provenance["detail"]["source_target_type"] == "integrations.notificationdestination"


def test_nested_movement_ids_are_namespaced_without_changing_counts():
    from apps.tenant_migration.audit_references import (
        AUDIT_META_REFERENCES,
        SOURCE_ID_PREFIX,
        AuditReferenceDisposition,
    )

    writer = object.__new__(ReferenceProvenanceWriter)
    writer._audit_meta = AUDIT_META_REFERENCES
    writer._source_id_prefix = SOURCE_ID_PREFIX
    writer._audit_disposition = AuditReferenceDisposition

    metadata = {
        "lines": [{
            "product_id": 14,
            "movements": [{"ledger_entry_id": 72, "delta": 3}],
            "after": {"available_quantity": 8},
        }],
    }
    projected = writer._project_audit_meta("stocktake.adjustments_applied", metadata)
    line = projected["lines"][0]
    assert line["product_id"] == f"{SOURCE_ID_PREFIX}14"
    assert line["movements"] == [{"ledger_entry_id": f"{SOURCE_ID_PREFIX}72", "delta": 3}]
    assert line["after"]["available_quantity"] == 8
    assert metadata["lines"][0]["product_id"] == 14


@pytest.mark.django_db
def test_api_client_patch_audits_the_label_but_keeps_the_concurrently_rotated_secret(monkeypatch):
    from apps.admin_api.api_client_views import ApiClientDetailView
    from apps.apiclients.models import ApiClient

    space, actor = make_space("fx-l-api-client-patch"), make_actor()
    client = APIClient()
    force_recent_authenticate(client, actor)
    credential, _ = ApiClient.issue(
        makerspace=space, label="Original", scopes=["public:read"],
        allowed_origins=["https://app.example"], client_type="server",
    )
    original_save = ApiClientDetailView.perform_update
    rotated = {}

    def save_after_rotation(view, serializer):
        response = client.post(reverse("admin-api-client-rotate-secret", args=[credential.pk]))
        assert response.status_code == 200
        rotated["secret"] = response.data["client_secret"]
        original_save(view, serializer)

    monkeypatch.setattr(ApiClientDetailView, "perform_update", save_after_rotation)
    response = client.patch(reverse("admin-api-client", args=[credential.pk]), {"label": "Updated"}, format="json")
    assert response.status_code == 200
    credential.refresh_from_db()
    assert credential.get_secret() == rotated["secret"]
    event = AuditLog.objects.get(action="api_client.updated", target_id=str(credential.pk))
    assert event.meta == {"before": {"label": "Original"}, "after": {"label": "Updated"}}
    assert rotated["secret"] not in str(event.meta)


@pytest.mark.django_db
def test_native_client_edit_preserves_a_concurrent_secret_and_redacts_smtp_password():
    from apps.apiclients.admin_clients import ApiClientAdmin
    from apps.apiclients.models import ApiClient

    space, actor = make_space("fx-l-control-client"), make_actor()
    credential, _ = ApiClient.issue(
        makerspace=space, label="Original", scopes=["public:read"],
        allowed_origins=["https://app.example"], client_type="server",
    )
    stale = ApiClient.objects.get(pk=credential.pk)
    stale.label = "Updated"
    credential.set_secret("concurrent-rotation")
    credential.save(update_fields=("secret_encrypted",))
    request = RequestFactory().post("/control/apiclients/apiclient/")
    request.user = actor
    data = {"label": "Updated", "smtp_password": "new-smtp-password"}
    form = SimpleNamespace(cleaned_data=data, changed_data=list(data))
    ApiClientAdmin(ApiClient, AdminSite()).save_model(request, stale, form, change=True)

    credential.refresh_from_db()
    assert (credential.label, credential.get_secret()) == ("Updated", "concurrent-rotation")
    event = AuditLog.objects.get(action="api_client.updated", target_id=str(credential.pk))
    unmoved = {"makerspace_id": space.pk, "is_active": True}
    assert event.meta == {
        "surface": "control", "before": unmoved, "after": unmoved,
        "fields": ["label"], "settings_fields": ["smtp_password"],
    }
    assert "new-smtp-password" not in str(event.meta)
