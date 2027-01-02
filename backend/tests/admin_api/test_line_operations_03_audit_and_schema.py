"""Audit rollback, platform defaults, concealment and OpenAPI regressions for line-operations-03."""

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.http import Http404
from django.urls import reverse
from drf_spectacular.generators import SchemaGenerator
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.accounts.models_social import PlatformSocialAuthSettings
from apps.admin_api.views_recipient_rules import _access as recipient_access
from apps.admin_api.views_security_settings import _space as security_space
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.inventory.models import Category
from apps.makerspaces.models import MakerspaceMembership, SubdomainRequest
from apps.payments.models import PlatformStripeConnectSettings
from apps.separability import registry
from tests.admin_api.test_machine_files_cells_mf2 import PAYLOAD, _manager_world, _override, _type_url
from tests.admin_api.test_flow_staff_desk_1_0_0 import _walk_in, setup
from tests.return_helpers import authenticated_client, make_member, make_space, make_user

pytestmark = pytest.mark.django_db


def outcome(response):
    return response.status_code, response.data.get("code")


class AuditWriteFailed(Exception):
    pass


def _fail_audit(monkeypatch, expected_action):
    original = audit.record

    def record(actor, action, **kwargs):
        if action == expected_action:
            raise AuditWriteFailed(action)
        return original(actor, action, **kwargs)

    monkeypatch.setattr(audit, "record", record)


@pytest.mark.parametrize("method", ("post", "patch", "delete"))
def test_category_write_rolls_back_when_audit_fails(monkeypatch, method):
    space = make_space("ops03-category")
    manager = make_member("ops03-category-manager", space)
    client = authenticated_client(manager)
    category = Category.objects.create(makerspace=space, name="Old", slug="old")
    if method == "post":
        action, url, payload = "category.created", reverse("admin-categories", args=[space.pk]), {"name": "New"}
    else:
        action = "category.updated" if method == "patch" else "category.deleted"
        url, payload = reverse("admin-category-detail", args=[category.pk]), {"name": "New"}
    before = list(Category.objects.order_by("pk").values())  # a new space brings its default categories
    assert "Old" in {row["name"] for row in before}
    _fail_audit(monkeypatch, action)
    with pytest.raises(AuditWriteFailed, match=action):
        getattr(client, method)(url, payload, format="json")
    assert list(Category.objects.order_by("pk").values()) == before


@pytest.mark.parametrize("method", ("patch", "post"))
def test_type_email_template_write_rolls_back_when_audit_fails(monkeypatch, method):
    lab, client = _manager_world()
    row = _override(lab, active=True)
    if method == "patch":
        action, url = "email_template.type_updated", _type_url(lab)
    else:
        action, url = "email_template.type_reset", _type_url(lab, "admin-machine-type-email-template-reset")
    _fail_audit(monkeypatch, action)
    with pytest.raises(AuditWriteFailed, match=action):
        getattr(client, method)(url, PAYLOAD, format="json")
    row.refresh_from_db()
    assert row.subject == "Old"


def test_domain_verification_write_rolls_back_when_audit_fails(monkeypatch, settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ""
    space = make_space("ops03-domain")
    space.frontend_domain = "ops03-domain.example.test"
    space.frontend_domain_status = space.DomainStatus.PENDING
    space.save(update_fields=["frontend_domain", "frontend_domain_status"])
    user = make_user("ops03-domain-root", User.Role.SUPERADMIN, access_status="active")
    _fail_audit(monkeypatch, "makerspace.domain_verify_attempt")
    with pytest.raises(AuditWriteFailed, match="makerspace.domain_verify_attempt"):
        authenticated_client(user).post(reverse("makerspace-verify-domain", args=[space.pk]))
    space.refresh_from_db()
    assert space.frontend_domain_status == space.DomainStatus.PENDING
    assert space.domain_verified_at is None


def test_notification_recipient_toggle_rolls_back_when_audit_fails(monkeypatch):
    space = make_space("ops03-notification")
    manager = make_member("ops03-notification-manager", space)
    recipient = make_member("ops03-recipient", space, "inventory_manager", User.Role.REQUESTER)
    row = MakerspaceMembership.staff_tracks.get(makerspace=space, user=recipient)
    _fail_audit(monkeypatch, "makerspace.notification_recipients_updated")
    with pytest.raises(AuditWriteFailed, match="makerspace.notification_recipients_updated"):
        authenticated_client(manager).patch(
            reverse("admin-notification-recipients", args=[space.pk]),
            {"recipients": [{"id": row.pk, "receives_notifications": not row.receives_notifications}]},
            format="json",
        )
    assert MakerspaceMembership.staff_tracks.get(pk=row.pk).receives_notifications == row.receives_notifications


@pytest.mark.parametrize(
    ("route", "model", "field", "value", "action"),
    [
        ("admin-platform-social-auth-settings", PlatformSocialAuthSettings, "github_client_id", "ops03",
         "platform.social_auth_settings_updated"),
        ("admin-platform-payment-settings", PlatformStripeConnectSettings, "application_fee_bps", 125,
         "platform.stripe_connect_settings_updated"),
    ],
)
def test_platform_write_and_its_audit_commit_together(monkeypatch, settings, route, model, field, value, action):
    settings.PLATFORM_DOMAIN_SUFFIX = ".managed.test"
    root = make_user("ops03-platform", User.Role.SUPERADMIN, access_status="active")
    original = model.load()
    client = authenticated_client(root)
    url = reverse(route)
    with monkeypatch.context() as broken:
        _fail_audit(broken, action)
        with pytest.raises(AuditWriteFailed, match=action):
            client.patch(url, {field: value}, format="json", HTTP_HOST="localhost")
    assert getattr(model.objects.get(pk=original.pk), field) == getattr(original, field)
    response = client.patch(url, {field: value}, format="json", HTTP_HOST="localhost")
    assert outcome(response) == (200, None), response.data
    assert AuditLog.objects.get(action=action).meta["changed_fields"] == [field]


def test_subdomain_request_rolls_back_when_audit_fails(monkeypatch, settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.tech"
    settings.INFRA_HOSTS = {"testserver"}
    space = make_space("ops03-subdomain")
    manager = make_member("ops03-subdomain-manager", space)
    _fail_audit(monkeypatch, "makerspace.subdomain_requested")
    with pytest.raises(AuditWriteFailed, match="makerspace.subdomain_requested"):
        authenticated_client(manager).post(
            reverse("admin-makerspace-subdomain-request", args=[space.pk]),
            {"requested_label": "ops03-subdomain"}, format="json", HTTP_HOST="testserver",
        )
    assert not SubdomainRequest.objects.filter(makerspace=space).exists()


def test_claim_code_issue_response_is_private():
    space, _, client, _, (walk_in, _) = setup(False)
    _walk_in(walk_in)
    response = client.post(reverse("admin-member-claim-code-list-create", args=[space.pk]),
                           {"membership_id": walk_in.pk}, format="json")
    assert response.status_code == 201 and response.data["code"], response.status_code
    assert response["Cache-Control"] == "private, no-store"


def test_webhook_signing_secret_issue_and_rotation_are_private(settings):
    settings.MANAGED_PLANS_ENABLED = False
    space = make_space("ops03-webhook")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"webhook", "notifications"})
    space.save(update_fields=["enabled_modules"])
    client = authenticated_client(make_member("ops03-webhook-manager", space))
    created = client.post(reverse("admin-notification-destinations", args=[space.pk]),
                          {"channel": "webhook", "label": "Ops", "webhook_url": "https://8.8.8.8/hooks"}, format="json")
    assert outcome(created) == (201, None) and created.data["signing_secret"], created.status_code
    rotated = client.post(reverse("admin-notification-destination-rotate-secret", args=[space.pk, created.data["id"]]),
                          {"grace_hours": 0}, format="json")
    assert outcome(rotated) == (200, None) and rotated.data["signing_secret"], rotated.status_code
    for response in (created, rotated):
        assert response["Cache-Control"] == "private, no-store"


def test_module_defaults_count_aliases_and_exclude_unavailable_modules(monkeypatch):
    # An app is on or off from the moment the server starts, so the started state is what changes here.
    monkeypatch.setitem(registry._runtime_apps._entries, "payments_rail", False)
    space = make_space("ops03-module-defaults")
    space.enabled_modules = sorted((set(space.enabled_modules) - {"machine_service"}) | {"printing", "payments"})
    space.save(update_fields=["enabled_modules"])
    root = make_user("ops03-defaults-root", User.Role.SUPERADMIN, access_status="active")
    response = authenticated_client(root).get(reverse("admin-platform-module-defaults"))
    assert outcome(response) == (200, None), response.data
    rows = {row["key"]: row for row in response.data["modules"]}
    assert rows["machine_service"]["spaces_on"] == 1
    assert (rows["payments"]["spaces_on"], rows["payments"]["on_for_new_spaces"]) == (0, False)


@pytest.mark.parametrize(
    ("resolve", "route"),
    [(recipient_access, "admin-notification-recipient-rules"), (security_space, "admin-makerspace-security-settings")],
)
def test_foreign_settings_are_indistinguishable_from_missing_settings(resolve, route):
    own = make_space("ops03-settings-own")
    foreign = make_space("ops03-settings-foreign")
    actor = make_member("ops03-settings-inventory", own, "inventory_manager", User.Role.REQUESTER)
    request = SimpleNamespace(user=actor)
    with pytest.raises(PermissionDenied) as local:
        resolve(request, own.pk)
    assert (local.value.status_code, local.value.get_codes()) == (403, "permission_denied")
    for pk in (foreign.pk, 987654321):
        with pytest.raises(Http404):
            resolve(request, pk)
    client = authenticated_client(actor)
    other = client.get(reverse(route, args=[foreign.pk]))
    missing = client.get(reverse(route, args=[987654321]))
    assert outcome(other) == outcome(missing) == (404, "not_found")
    assert other.data == missing.data


def test_inventory_read_cannot_see_makerspace_settings_fields():
    space = make_space("ops03-config-read")
    values = {"smtp_host": "smtp.example.test", "smtp_username": "mail",
              "domain_verification_token": "proof", "public_api_key": "public-key"}
    for key, value in values.items():
        setattr(space, key, value)
    space.save(update_fields=list(values))
    inventory = make_member("ops03-config-inventory", space, "inventory_manager", User.Role.REQUESTER)
    manager = make_member("ops03-config-owner", space)
    for actor, settings_visible in ((inventory, False), (manager, True)):
        client = authenticated_client(actor)
        detail = client.get(reverse("admin-makerspace", args=[space.pk]))
        listing = client.get(reverse("admin-makerspaces"))
        assert outcome(detail) == (200, None), detail.data
        assert listing.status_code == 200, listing.data
        listed = next(row for row in listing.data if row["id"] == space.pk)
        for row in (detail.data, listed):
            assert {key: row[key] for key in values if key in row} == (values if settings_visible else {})


@pytest.mark.parametrize(("filename", "methods"), [
    ("views_categories.py", {"perform_create", "perform_update", "perform_destroy"}),
    ("views_email_templates_types.py", {"patch", "post"}),
    ("views_domain_verification.py", {"post"}),
    ("views_notification_recipients.py", {"patch"}),
    ("views_platform_social.py", {"perform_update"}),
    ("views_platform_payments.py", {"_save"}),  # Stripe is asked before the transaction
    ("views_subdomain_requests.py", {"create"}),
])
def test_audited_writes_use_an_outer_atomic_boundary(filename, methods):
    source = Path(__file__).resolve().parents[2] / "apps" / "admin_api" / filename
    tree = ast.parse(source.read_text(encoding="utf-8"))
    audited_methods = {
        node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name in methods
        and any(isinstance(call, ast.Call) and ast.unparse(call.func) == "audit.record" for call in ast.walk(node))
    }
    assert audited_methods.keys() == methods
    for node in audited_methods.values():
        assert "transaction.atomic" in {ast.unparse(decorator) for decorator in node.decorator_list}, node.name


@pytest.mark.parametrize("filename", ("views_machine_induction.py", "views_machine_induction_upcoming.py"))
def test_retired_induction_handlers_have_no_workflow_body(filename):
    source = Path(__file__).resolve().parents[2] / "apps" / "admin_api" / filename
    tree = ast.parse(source.read_text(encoding="utf-8"))
    handlers = [method for klass in tree.body if isinstance(klass, ast.ClassDef)
                and "RetiredCertificationView" in {ast.unparse(base) for base in klass.bases}
                for method in klass.body if isinstance(method, ast.FunctionDef)]
    assert handlers
    for method in handlers:
        assert [ast.unparse(statement) for statement in method.body] == ["raise CertificationsRetired()"]


def test_audited_route_schema_titles_and_errors():
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    expected = {
        "List makerspace roles", "List the membership roster", "List membership requests",
        "Witness a member's waiver acceptance", "Save a space pack profile",
    }
    summaries = {entry.get("summary") for operations in paths.values() for entry in operations.values()}
    assert expected <= summaries
    post = next(operation["post"] for path, operation in paths.items() if path.endswith("/admin/users/space-managers"))
    assert post["summary"] == "Retired legacy staff membership creation"
    for suffix, method, errors in (
        ("/notification-rules", "patch", {"401", "403"}),
        ("/notification-recipient-rules", "put", {"401", "404"}),
        ("/reset-password", "post", {"400", "401", "403", "404"}),
    ):
        for path, operations in paths.items():
            if "/admin/" in path and path.endswith(suffix) and method in operations:
                assert errors <= operations[method]["responses"].keys(), path
                break
        else:
            pytest.fail(f"Missing operation for {method} {suffix}")
