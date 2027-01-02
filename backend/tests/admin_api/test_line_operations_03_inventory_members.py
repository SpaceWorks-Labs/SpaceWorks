"""Regressions for the inventory, makerspace and member findings in line-operations-03."""

import ast
import inspect
import socket
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.boxes.models import QrCode, QrScanEvent
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces import setup_settings
from apps.makerspaces.models import Makerspace, MembershipRequest, MembershipVouch
from tests.makerspaces.test_membership_plans import plan
from tests.return_helpers import authenticated_client, make_member, make_product, make_space, make_user
from tests.test_inventory_lending_history import create_lend

pytestmark = pytest.mark.django_db

SECRETS = {
    "telegram_bot_token": "test-bot",
    "smtp_password": "test-smtp",
    "slack_webhook_url": "https://example.test/slack",
    "mattermost_webhook_url": "https://example.test/mattermost",
    "discord_webhook_url": "https://example.test/discord",
}


def outcome(response):
    return response.status_code, response.data.get("code")


def _switch(space, *, modules=(), features=(), off=()):
    space.enabled_modules = sorted(set(space.enabled_modules) | set(modules))
    space.enabled_features = sorted((set(space.enabled_features) | set(features)) - set(off))
    space.save(update_fields=["enabled_modules", "enabled_features"])


def test_create_makerspace_encrypts_every_integration_secret(monkeypatch):
    # Only the DNS answer is made up: the address check itself runs.
    monkeypatch.setattr("apps.integrations.webhook_validation.socket.getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))])
    root = make_user("ops03-root", User.Role.SUPERADMIN, access_status="active")
    response = authenticated_client(root).post(
        reverse("admin-makerspaces"),
        {"name": "Secret test space", "slug": "ops03-secrets", "public_code": "OP03",
         "organization_name": "Secret test owner", **SECRETS},
        format="json",
    )
    assert outcome(response) == (201, None), response.data
    assert response["Cache-Control"] == "private, no-store"
    space = Makerspace.objects.get(pk=response.data["id"])
    for field, value in SECRETS.items():
        assert getattr(space, field).startswith("fernet:")
        assert getattr(space, f"get_{field}")() == value
        assert field not in response.data


def test_backfill_encrypts_plaintext_and_keeps_ciphertext_and_blanks(caplog):
    space = make_space("ops03-backfill")
    space.set_smtp_password("already encrypted")
    ciphertext = space.smtp_password
    legacy_token = chr(0x1f5a8) * 200
    Makerspace.objects.filter(pk=space.pk).update(
        smtp_password=ciphertext, telegram_bot_token=legacy_token, slack_webhook_url=SECRETS["slack_webhook_url"],
    )
    space.refresh_from_db()
    assert space.get_telegram_bot_token() == legacy_token
    assert [(record.message, record.secret_field) for record in caplog.records
            if record.message == "legacy_plaintext_secret"] == [("legacy_plaintext_secret", "telegram_bot_token")]

    migration = import_module("apps.makerspaces.migrations.0170_encrypt_legacy_integration_secrets")
    schema_editor = SimpleNamespace(connection=connection)
    migration.backfill(apps, schema_editor)
    space.refresh_from_db()
    after = space.telegram_bot_token
    assert after.startswith("fernet:") and after != legacy_token
    assert space.get_telegram_bot_token() == legacy_token
    assert space.get_slack_webhook_url() == SECRETS["slack_webhook_url"]
    assert space.smtp_password == ciphertext
    assert space.discord_webhook_url == ""
    migration.backfill(apps, schema_editor)
    space.refresh_from_db()
    assert space.telegram_bot_token == after


def test_individual_creation_above_unit_limit_creates_no_stock():
    space = make_space("ops03-unit-limit")
    _switch(space, modules=("asset_units", "public_inventory"), features=("loans.enabled",))
    manager = make_member("ops03-unit-manager", space)
    response = authenticated_client(manager).post(
        reverse("admin-inventory", args=[space.pk]),
        {"name": "Units", "tracking_mode": "individual", "total_quantity": 501}, format="json",
    )
    assert outcome(response) == (400, "conversion_unit_limit"), response.data
    assert not InventoryProduct.objects.filter(makerspace=space, name="Units").exists()
    assert not InventoryAsset.objects.filter(makerspace=space).exists()


def test_renaming_plan_preserves_its_archived_renewal_target():
    space = make_space("ops03-archived-plan")
    _switch(space, modules=("membership", "member_accounts"), features=("membership.plan_rules",))
    manager = make_member("ops03-plan-manager", space)
    target = plan(space, "Archived target")
    target.archived_at = timezone.now()
    target.save(update_fields=["archived_at"])
    original = plan(space, "Original")
    rule = {"target_plan_id": target.pk, "after_years": 2}
    type(original).objects.filter(pk=original.pk).update(renew_into=rule)
    response = authenticated_client(manager).patch(
        reverse("admin-membership-plan-detail", args=[original.pk]), {"name": "Gold"}, format="json",
    )
    assert outcome(response) == (200, None), response.data
    original.refresh_from_db()
    assert (original.name, original.renew_into) == ("Gold", rule)


def test_setup_plan_applies_the_public_plan_feature_gate():
    space = make_space("ops03-plan-setup")
    _switch(space, modules=("membership", "member_accounts"), off=("membership.public_plans",))
    manager = make_member("ops03-setup-manager", space)
    with pytest.raises(PermissionDenied) as refused:
        setup_settings.save_plan(manager, space, {"name": "Public plan", "interval": "monthly",
                                                  "amount": "0.00", "currency": "usd", "is_public": True})
    assert (refused.value.status_code, refused.value.detail["code"], refused.value.detail["feature"]) == (
        403, "feature_disabled", "membership.public_plans",
    )


def test_every_setup_serializer_passes_the_makerspace_context():
    tree = ast.parse(inspect.getsource(setup_settings))
    constructors = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name) and node.func.id.endswith("Serializer")]
    assert constructors
    for node in constructors:
        context = next((kw.value for kw in node.keywords if kw.arg == "context"), None)
        assert isinstance(context, ast.Dict), node.func.id
        assert any(isinstance(key, ast.Constant) and key.value == "makerspace"
                   and isinstance(value, ast.Name) and value.id == "space"
                   for key, value in zip(context.keys, context.values)), node.func.id


def test_asset_qr_queries_do_not_grow_with_page_size():
    space = make_space("ops03-asset-qr")
    _switch(space, modules=("asset_units", "public_inventory"), features=("loans.enabled",))
    manager = make_member("ops03-asset-manager", space)
    product = make_product(space)
    units = InventoryAsset.objects.bulk_create([
        InventoryAsset(makerspace=space, product=product, asset_tag=f"unit-{i:02d}") for i in range(6)
    ])
    qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=units[0].pk, created_by=manager)
    url = reverse("admin-inventory-assets", args=[product.pk])
    client = authenticated_client(manager)
    requests = []
    for size in (1, 6):
        with CaptureQueriesContext(connection) as captured:
            response = client.get(url, {"page_size": size})
        assert outcome(response) == (200, None), response.data
        assert len(response.data["results"]) == size
        assert response.data["results"][0]["qr_code_id"] == qr.pk
        requests.append(sum(QrCode._meta.db_table in item["sql"] for item in captured))
    assert requests[0] == requests[1] == 1


def test_roster_vouch_queries_do_not_grow_with_members():
    space = make_space("ops03-vouch")
    _switch(space, modules=("membership", "member_accounts"))
    manager = make_member("ops03-voucher", space)
    first = make_member("ops03-vouched", space, "member", User.Role.REQUESTER)
    request = MembershipRequest.objects.create(makerspace=space, kind="request", state="active", user=first)
    vouch = MembershipVouch.objects.create(
        makerspace=space, request=request, voucher=manager, expires_at=timezone.now() + timedelta(days=7),
    )
    client = authenticated_client(manager)
    url = reverse("admin-memberships-roster")
    queries = []
    for count in (1, 6):
        if count > 1:
            for i in range(5):
                make_member(f"ops03-vouch-member-{i}", space, "member", User.Role.REQUESTER)
        with CaptureQueriesContext(connection) as captured:
            response = client.get(url, {"makerspace_id": space.pk})
        assert outcome(response) == (200, None), response.data
        row = next(row for row in response.data["results"] if row["user"]["id"] == first.pk)
        assert [item["voucher_id"] for item in row["vouches"]] == [vouch.voucher_id]
        queries.append(sum(MembershipVouch._meta.db_table in item["sql"] for item in captured))
    assert queries[0] == queries[1] == 1


def test_password_reset_is_visible_in_the_space_audit_and_is_private(monkeypatch):
    space = make_space("ops03-reset")
    manager = make_member("ops03-reset-manager", space)
    member = make_member("ops03-reset-member", space, "member", User.Role.REQUESTER)
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)
    client = authenticated_client(manager)
    response = client.post(reverse("admin-user-reset-password", args=[member.pk]), {}, format="json")
    assert outcome(response) == (200, None), response.data
    assert response["Cache-Control"] == "private, no-store"
    audit = AuditLog.objects.get(action="user.password_reset_link_sent", target_id=str(member.pk))
    assert audit.makerspace_id == space.pk
    rows = client.get(reverse("admin-audit-logs"), {"action": "user.password_reset_link_sent"})
    assert outcome(rows) == (200, None), rows.data
    assert audit.pk in [row["id"] for row in rows.data["results"]]


def test_offset_lending_history_still_names_the_newest_borrower():
    space = make_space("ops03-lending")
    manager = make_member("ops03-lending-manager", space)
    product = make_product(space)
    now = timezone.now()
    first = create_lend(space, product, "ops03-newest", now, 1)
    second = create_lend(space, product, "ops03-next", now - timedelta(days=1), 1)
    response = authenticated_client(manager).get(
        reverse("admin-inventory-lending-history", args=[product.pk]), {"limit": 1, "offset": 1},
    )
    assert outcome(response) == (200, None), response.data
    assert response.data["last_borrower"]["id"] == first.pk
    assert [item["id"] for item in response.data["recent"]] == [second.pk]


def test_waiver_only_policy_refuses_a_json_array():
    space = make_space("ops03-waiver")
    _switch(space, modules=("presence",), off=("membership.guest_passes",))
    manager = make_member("ops03-waiver-manager", space)
    response = authenticated_client(manager).patch(
        reverse("admin-guest-pass-policy", args=[space.pk]), [{"bad": 1}], format="json",
    )
    assert (response.status_code, response.data["non_field_errors"][0].code) == (400, "invalid"), response.data


@pytest.mark.parametrize("route", ("admin-memberships-roster", "admin-membership-requests"))
@pytest.mark.parametrize("params", ({}, {"makerspace_id": "abc"}))
def test_member_list_validates_makerspace_query_parameter(route, params):
    space = make_space("ops03-roster-id")
    manager = make_member("ops03-roster-manager", space)
    response = authenticated_client(manager).get(reverse(route), params)
    assert (response.status_code, response.data["makerspace_id"].code) == (400, "invalid"), response.data


@pytest.mark.parametrize("key", ("joined_after", "joined_before"))
def test_roster_refuses_invalid_join_dates(key):
    space = make_space("ops03-roster-date")
    manager = make_member("ops03-roster-date-manager", space)
    response = authenticated_client(manager).get(
        reverse("admin-memberships-roster"), {"makerspace_id": space.pk, key: "2026-02-30"},
    )
    assert (response.status_code, response.data[key].code) == (400, "invalid"), response.data


def test_qr_history_caps_the_response_and_keeps_the_latest_events():
    space = make_space("ops03-qr-history")
    _switch(space, modules=("asset_units", "public_inventory"), features=("loans.enabled",))
    manager = make_member("ops03-qr-manager", space)
    asset = InventoryAsset.objects.create(makerspace=space, product=make_product(space), asset_tag="unit")
    qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk, created_by=manager)
    events = QrScanEvent.objects.bulk_create([
        QrScanEvent(makerspace=space, qr_code=qr, actor=manager, context="inventory_check") for _ in range(600)
    ])
    response = authenticated_client(manager).get(reverse("admin-inventory-asset-qr-history", args=[asset.pk]))
    assert outcome(response) == (200, None), response.data
    assert [row["id"] for row in response.data["scans"]] == [f"qr-{row.pk}" for row in reversed(events[-500:])]
