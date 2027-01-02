"""L01: every credential creator shares the tenant's final active-client slot."""
from itertools import combinations

import pytest
from cryptography.fernet import Fernet
from django.db import transaction
from django.urls import reverse
from rest_framework.exceptions import APIException

from apps.apiclients import key_request_decisions
from apps.apiclients.models import ApiClient, ApiClientImportApproval, ApiKeyRequest
from apps.audit.models import AuditLog
from apps.tenant_migration.tenant_restore_api_clients import reissue_approved_client
from tests.limits_0120.admin_capacity_helpers_cx7 import bound_form, row_for
from tests.makerspaces.test_daily_delivery_creator_races_cx7 import race
from tests.r2_superadmin_local.helpers import superadmin
from tests.stage4.helpers import bearer_client
from tests.tenant_migration.test_import_key_quota_cx7_p4a import files, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenant_migration]
KINDS = ("create", "reactivate", "approve", "control", "restore")
PAIRS = list(combinations(KINDS, 2))


def setup(kinds, settings, monkeypatch, tmp_path):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    space, records, store = world(settings, tmp_path)
    root = superadmin("wp4-mixed-client-root")
    monkeypatch.setattr(key_request_decisions, "notify_api_key_request_resolved", lambda row: None)
    commands = []
    for index, kind in enumerate(kinds):
        client = bearer_client(root, recent=True)
        if kind == "create":
            url = reverse("admin-api-clients", args=[space.pk])
            body = {"label": "WP4 web created", "client_type": "server", "scopes": ["public:read"],
                    "allowed_origins": ["https://example.test"]}
            commands.append(lambda client=client, url=url, body=body: http(client.post(url, body, format="json"), 201))
        elif kind == "reactivate":
            # Inactive fixtures are not counted. Their saved identity and secret
            # must survive a failed reactivation.
            row, _ = ApiClient.issue(label="WP4 dormant", makerspace=space,
                scopes=["public:read"], allowed_origins=["https://example.test"])
            row.is_active = False
            row.save(update_fields=["is_active"])
            url = reverse("admin-api-client", args=[row.pk])
            commands.append(lambda client=client, url=url: http(client.patch(url, {"is_active": True}, format="json"), 200))
        elif kind == "approve":
            request = ApiKeyRequest.objects.create(makerspace=space, label="WP4 requested",
                allowed_origins=["https://example.test"])
            commands.append(lambda request=request: service(lambda: key_request_decisions.approve(root, request)))
        elif kind == "restore":
            record = records[index]
            commands.append(lambda record=record: service(lambda: reissue_approved_client(
                makerspace=space, record=record, delivery_store=store)))
        else:
            row = row_for("api_clients", space, "WP4 control created")
            def control_create(row=row):
                # The real changeform holds form validation's capacity lock
                # through save_model, not just until is_valid returns.
                with transaction.atomic():
                    form, model_admin, request, _ = bound_form(row, root)
                    if not form.is_valid():
                        assert set(form.errors) == {"__all__"}, form.errors
                        assert [error.code for error in form.non_field_errors().as_data()] == ["limit_reached"]
                        return 400, "limit_reached"
                    model_admin.save_model(request, form.save(commit=False), form, False)
                return 201, "created"
            commands.append(control_create)
    return space, commands


def http(response, success):
    if response.status_code == success:
        assert response.data.get("code") is None
        return 201, "created"
    assert (response.status_code, response.data["code"]) == (400, "limit_reached"), response.data
    return response.status_code, str(response.data["code"])


def service(command):
    try:
        command()
    except APIException as error:
        assert (error.status_code, str(error.detail["code"])) == (400, "limit_reached")
        return error.status_code, str(error.detail["code"])
    return 201, "created"


def snapshot(space, tmp_path):
    return ({model.__name__: list(model.objects.order_by("pk").values())
        for model in (ApiClient, ApiClientImportApproval, ApiKeyRequest, AuditLog)},
        type(space).objects.values_list("cors_allowed_origins", flat=True).get(pk=space.pk), files(tmp_path))


@pytest.mark.parametrize("first,second", PAIRS)
@pytest.mark.parametrize("reverse_order", [False, True])
def test_mixed_credential_creators_max_next_preserve_rows_secrets_and_delivery_files(
        first, second, reverse_order, settings, monkeypatch, tmp_path):
    space, commands = setup((first, second), settings, monkeypatch, tmp_path)
    if reverse_order:
        commands.reverse()
    assert commands[0]() == (201, "created")
    before = snapshot(space, tmp_path)
    assert commands[1]() == (400, "limit_reached")
    assert snapshot(space, tmp_path) == before
    assert ApiClient.objects.filter(makerspace=space, is_active=True).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("first,second", PAIRS)
def test_mixed_credential_creators_race_for_exactly_one_slot(first, second, settings, monkeypatch, tmp_path):
    space, commands = setup((first, second), settings, monkeypatch, tmp_path)
    assert sorted(race(lambda index: commands[index]())) == [(201, "created"), (400, "limit_reached")]
    assert ApiClient.objects.filter(makerspace=space, is_active=True).count() == 1
    winner = ApiClient.objects.get(makerspace=space, is_active=True)
    assert AuditLog.objects.filter(makerspace=space, target_id=str(winner.pk), action__in=[
        "api_client.created", "api_client.updated", "tenant_migration.api_client_reissued"]).count() == 1
    prepared = files(tmp_path)
    assert set(prepared) == ({winner.import_provenance_digest + ".secret.json"}
                            if winner.import_provenance_digest else set())


@pytest.mark.parametrize("kind", KINDS)
def test_each_creator_zero_then_restored_uses_the_same_pending_identity(kind, settings, monkeypatch, tmp_path):
    space, commands = setup((kind,), settings, monkeypatch, tmp_path)
    space.resource_limit_overrides = {"api_clients": 0}
    space.save(update_fields=["resource_limit_overrides"])
    before = snapshot(space, tmp_path)
    assert commands[0]() == (400, "limit_reached")
    assert snapshot(space, tmp_path) == before
    space.resource_limit_overrides = {"api_clients": 1}
    space.save(update_fields=["resource_limit_overrides"])
    assert commands[0]() == (201, "created")
    assert ApiClient.objects.filter(makerspace=space, is_active=True).count() == 1
