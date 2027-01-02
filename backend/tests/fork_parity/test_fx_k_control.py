"""Control-plane forms expose metadata editing without bypassing service writes."""
import pytest
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import User
from apps.apiclients.admin_forms import ApiClientAdminForm
from apps.apiclients.models import ApiClient, ApiKeyRequest
from apps.boxes.models import Box, QrCode
from apps.hardware_requests.models import PublicProblemReport
from apps.inventory.models import Category, InventoryAsset, InventoryProduct
from apps.machines.models import Machine, MachineType
from apps.makerspaces.admin_capabilities import MakerspaceAdminForm
from apps.makerspaces.models import Makerspace
from apps.operations.models import QrPrintBatch, StocktakeSession
from apps.payments.models import MakerspacePaymentSettings
from apps.presence.models import PresenceSession
from apps.procurement.models import ToBuyItem
from apps.tenant_migration.gate_errors import SourceMigrationGateUnavailable
from config.unfold import UNFOLD
from tests.account_split.p3_helpers import context
from tests.accounts.reauth_helpers import force_recent_control_login
from tests.accounts.ua1_helpers import platform
from tests.module_helpers import disable_module
from tests.stage4.helpers import bearer_client

pytestmark = pytest.mark.django_db


def control_request():
    request = RequestFactory().get("/control/")
    request.user = platform("fx-k-control")
    return request


def test_p3_9_presence_history_disables_single_and_bulk_delete():
    request = control_request()
    editor = admin.site._registry[PresenceSession]
    assert editor.has_delete_permission(request, PresenceSession()) is False
    assert "delete_selected" not in editor.get_actions(request)


def test_p3_12_control_payment_settings_cannot_move_or_be_deleted(client):
    force_recent_control_login(client, control_request().user)
    space = Makerspace.objects.create(name="FX-K payment settings", slug="fx-k-payment-settings")
    row = MakerspacePaymentSettings.objects.create(makerspace=space)
    url = reverse("admin:payments_makerspacepaymentsettings_change", args=[row.pk])
    page = client.get(url)
    assert page.status_code == 200
    assert "makerspace" not in page.context["adminform"].form.fields
    delete = reverse("admin:payments_makerspacepaymentsettings_delete", args=[row.pk])
    assert client.post(delete, {"post": "yes"}).status_code == 403
    assert MakerspacePaymentSettings.objects.filter(pk=row.pk, makerspace=space).exists()


@pytest.mark.parametrize(("model", "protected"), [
    (Category, {"makerspace"}), (InventoryProduct, {"makerspace"}), (Box, {"makerspace"}),
    (MachineType, {"makerspace"}), (Machine, {"makerspace", "machine_type"}),
    (ToBuyItem, {"makerspace", "kind"}), (QrPrintBatch, {"makerspace"}),
])
def test_p3_14_existing_admin_rows_cannot_move_between_tenants(model, protected):
    request = control_request()
    editor = admin.site._registry[model]
    current = editor.get_readonly_fields(request, model())
    assert protected <= set(current)


def test_p3_15_product_add_and_change_exclude_workflow_quantities(client):
    force_recent_control_login(client, control_request().user)
    space = Makerspace.objects.create(name="FX-K catalogue", slug="fx-k-control-product")
    item = InventoryProduct.objects.create(makerspace=space, name="Tool")
    readonly = {"total_quantity", "available_quantity", "reserved_quantity", "issued_quantity",
                "damaged_quantity", "lost_quantity", "needs_fix_quantity", "tracking_mode"}
    for name, args in [("add", []), ("change", [item.pk])]:
        response = client.get(reverse(f"admin:inventory_inventoryproduct_{name}", args=args))
        assert response.status_code == 200
        assert not readonly.intersection(response.context["adminform"].form.fields)
    assert client.post(reverse("admin:inventory_inventoryproduct_delete", args=[item.pk]), {"post": "yes"}).status_code == 403
    assert InventoryProduct.objects.filter(pk=item.pk).exists()


@pytest.mark.parametrize(("model", "fields"), [
    (User, {"access_status", "restriction_reason"}),
    (PublicProblemReport, {"resolved_at", "resolved_by"}),
    (ApiKeyRequest, {"status"}),
    (StocktakeSession, {"makerspace", "status", "approved_at"}),
    (InventoryAsset, {"product", "status"}),
    (QrCode, {"status", "target_id"}),
])
def test_p3_18_admin_forms_keep_service_fields_readonly(model, fields):
    request = control_request()
    assert fields <= set(admin.site._registry[model].get_readonly_fields(request, model()))
    assert "slug" in admin.site._registry[MachineType].get_readonly_fields(request, MachineType(is_builtin=True))


def test_p3_19_api_key_resolution_note_freezes_after_decision():
    request = control_request()
    editor = admin.site._registry[ApiKeyRequest]
    assert "resolution_note" not in editor.get_readonly_fields(request, ApiKeyRequest(status="pending"))
    assert "resolution_note" in editor.get_readonly_fields(request, ApiKeyRequest(status="approved"))


def test_p3_20_lone_smtp_port_is_validated_against_target_host(settings):
    settings.ALLOW_PRIVATE_SMTP_HOSTS = False
    space = Makerspace.objects.create(name="FX-K SMTP", slug="fx-k-api-client-smtp")
    Makerspace.objects.filter(pk=space.pk).update(smtp_host="smtp.example.test")
    form = ApiClientAdminForm(data={"label": "Test client", "makerspace": space.pk, "smtp_port": 6379})

    assert not form.is_valid()
    assert list(form.errors["smtp_port"]) == ["SMTP port must be one of 25, 465, 587, or 2525."]


def test_p3_20_client_add_preserves_existing_smtp_settings():
    space = Makerspace.objects.create(name="FX-K SMTP retained", slug="fx-k-retained-smtp")
    Makerspace.objects.filter(pk=space.pk).update(
        smtp_host="smtp.example.test", smtp_port=2525, smtp_from_email="desk@example.test",
    )
    space.refresh_from_db()
    form = ApiClientAdminForm(data={"label": "Additional client", "makerspace": space.pk,
                                   "smtp_host": "", "smtp_port": "", "smtp_from_email": ""})
    form.cleaned_data = {"smtp_host": "", "smtp_port": None, "smtp_from_email": ""}

    admin.site._registry[ApiClient]._save_makerspace_settings(ApiClient(makerspace=space), form)

    space.refresh_from_db()
    assert (space.smtp_host, space.smtp_port, space.smtp_from_email) == ("smtp.example.test", 2525, "desk@example.test")


def test_p3_21_procurement_status_is_service_owned():
    request = control_request()
    editor = admin.site._registry[ToBuyItem]
    assert "status" in editor.get_readonly_fields(request, ToBuyItem())


def test_p3_22_control_validates_and_normalizes_custom_hostname():
    space = Makerspace.objects.create(name="FX-K hostnames", slug="fx-k-hostname")
    form = MakerspaceAdminForm(instance=space)
    form.cleaned_data = {"frontend_domain": "https://Lab.Example/admin"}
    assert form.clean_frontend_domain() == "lab.example"

    form.cleaned_data = {"frontend_domain": "not a host!"}
    with pytest.raises(ValidationError) as refusal:
        form.clean_frontend_domain()
    assert refusal.value.code == "invalid"


@pytest.mark.parametrize("model", [QrCode, PublicProblemReport, StocktakeSession, InventoryAsset])
def test_p3_23_service_rows_cannot_be_hand_added_or_deleted(model):
    request = control_request()
    editor = admin.site._registry[model]
    assert editor.has_add_permission(request) is False
    assert editor.has_delete_permission(request, model()) is False
    assert "delete_selected" not in editor.get_actions(request)


def test_p3_25_control_address_requests_are_for_managed_deployments(monkeypatch):
    request = control_request()
    entry = next(item for group in UNFOLD["SIDEBAR"]["navigation"] for item in group["items"]
                 if item["catalog_key"] == "makerspaces.subdomainrequest")
    monkeypatch.delenv("PLATFORM_DOMAIN_SUFFIX", raising=False)
    assert entry["permission"](request) is False
    monkeypatch.setenv("PLATFORM_DOMAIN_SUFFIX", ".example.test")
    assert entry["permission"](request) is True


def test_p3_26_direct_control_capability_save_requires_held_source_boundary():
    request = control_request()
    space = Makerspace.objects.create(name="FX-K source boundary", slug="fx-k-source-boundary")
    form = MakerspaceAdminForm(instance=space)
    form.cleaned_data = {}
    before = list(space.enabled_modules)
    space.enabled_features = [*space.enabled_features, "membership.join_order"]

    with CaptureQueriesContext(connection) as queries:
        with pytest.raises(SourceMigrationGateUnavailable) as refusal:
            admin.site._registry[Makerspace].save_model(request, space, form, change=True)

    assert refusal.value.code == "tenant_migration_gate_unavailable"
    assert not any("FOR UPDATE" in query["sql"].upper() for query in queries.captured_queries)
    space.refresh_from_db()
    assert space.enabled_modules == before
    assert "membership.join_order" not in space.enabled_features


def test_p3_30_duplicate_container_label_returns_typed_validation_error(settings):
    ctx = context(settings)
    ctx.space.enabled_modules = sorted(set(ctx.space.enabled_modules) | {"containers"})
    ctx.space.save(update_fields=["enabled_modules"])
    api = bearer_client(ctx.manager, recent=True)
    first = Box.objects.create(makerspace=ctx.space, label="Taken")
    other = Box.objects.create(makerspace=ctx.space, label="Other")
    base = f"/api/v1/admin/makerspace/{ctx.space.pk}/containers"

    for response in [api.post(base, {"label": first.label}, format="json"),
                     api.patch(reverse("container-detail", args=[other.pk]), {"label": first.label}, format="json")]:
        assert response.status_code == 400, response.data
        assert response.data["code"] == "duplicate_container_label"
        assert "label" in response.data
    other.refresh_from_db()
    assert other.label == "Other"
    assert Box.objects.filter(makerspace=ctx.space, label="Taken").count() == 1


def test_p5_11_staff_role_policy_omits_roles_for_disabled_domains(settings):
    ctx = context(settings)
    disable_module(ctx.space, "machines")
    response = bearer_client(ctx.manager, recent=True).get(f"/api/v1/admin/makerspaces/{ctx.space.pk}/staff-roles/")

    assert response.status_code == 200, response.data
    role_slugs = {role["slug"] for role in response.data["policy"]["grantable_roles"]}
    assert {"machine_manager", "technician"}.isdisjoint(role_slugs)
    assert {"inventory_manager", "handover"} <= role_slugs
