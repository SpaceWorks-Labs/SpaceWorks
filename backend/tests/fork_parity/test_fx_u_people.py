from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.contrib import admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.admin.models import CHANGE, LogEntry
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from tests.accounts.reauth_helpers import force_recent_control_login
from tests.managed_hosting.test_billing_notifications import billing_world  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db
PASSWORD = "People lane test password 317!"
NEW_PASSWORD = "Replacement control password 825!"


def _operator():
    return User.objects.create_superuser(
        "fx-u-operator", password=PASSWORD, account_kind="platform", role=User.Role.SUPERADMIN,
    )


@pytest.mark.django_db(transaction=True)
def test_control_restriction_runs_in_a_real_transaction(client):
    operator = _operator()
    user = User.objects.create_user("fx-u-restrict", restriction_reason="Previous reason")
    force_recent_control_login(client, operator)
    response = client.post(reverse("admin:accounts_user_changelist"), {
        "action": "restrict_access", ACTION_CHECKBOX_NAME: [str(user.pk)], "index": "0",
        "control_confirmed": "yes", "apply": "1", "status": "suspended", "reason": "New reason",
    })
    assert response.status_code == 302
    user.refresh_from_db()
    assert (user.access_status, user.restriction_reason) == ("suspended", "New reason")
    row = AuditLog.objects.get(action="user.access_restricted", target_id=str(user.pk))
    assert row.meta == {"from": "active", "to": "suspended", "previous_reason": "Previous reason",
                        "status": "suspended", "reason": "New reason"}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("kind", ["person", "platform"])
def test_control_password_form_runs_in_a_real_transaction(client, kind):
    operator = _operator()
    if kind == "platform":
        target = User.objects.create_superuser(
            "fx-u-platform", password=PASSWORD, account_kind="platform", role=User.Role.SUPERADMIN,
        )
    else:
        target = User.objects.create_user("fx-u-person", password=PASSWORD)
    force_recent_control_login(client, operator)
    response = client.post(reverse("admin:auth_user_password_change", args=[target.pk]), {
        "password1": NEW_PASSWORD, "password2": NEW_PASSWORD, "set_usable_password": "true",
    })
    assert response.status_code == 302
    assert response.url == reverse("admin:accounts_user_change", args=[target.pk])
    target.refresh_from_db()
    assert target.check_password(NEW_PASSWORD)
    assert LogEntry.objects.filter(user=operator, object_id=str(target.pk), action_flag=CHANGE).count() == 1


def test_control_restore_at_retained_staff_seat_cap(client, monkeypatch):
    from apps.makerspaces import limits
    from tests.accounts.account_factories import make_staff

    operator = _operator()
    space = Makerspace.objects.create(name="Retained seat", slug="fx-u-retained-seat")
    target = make_staff(space, username="fx-u-retained-person")
    User.objects.filter(pk=target.pk).update(access_status="restricted", restriction_reason="Hold")
    monkeypatch.setattr(limits, "resource_limit", lambda _space, key: 1 if key == "staff" else None)
    force_recent_control_login(client, operator)
    response = client.post(reverse("admin:accounts_user_changelist"), {
        "action": "restore_access", ACTION_CHECKBOX_NAME: [str(target.pk)], "index": "0",
        "control_confirmed": "yes",
    })
    assert response.status_code == 302
    target.refresh_from_db()
    assert target.access_status == "active"
    row = AuditLog.objects.get(action="user.access_restored", makerspace=None, target_id=str(target.pk))
    assert row.meta == {"from": "restricted", "to": "active", "previous_reason": "Hold"}


def test_unrelated_control_edit_preserves_a_concurrent_restriction():
    from types import SimpleNamespace
    from apps.accounts.admin import UserAdmin

    operator = _operator()
    target = User.objects.create_user("fx-u-stale-profile", first_name="Original name")
    User.objects.filter(pk=target.pk).update(access_status="restricted", restriction_reason="New hold")
    target.username = "fx-u-stale-profile-renamed"
    target.first_name = "Masked edit"
    request = RequestFactory().post("/control/")
    request.user = operator
    form = SimpleNamespace(changed_data=["username", "first_name"])
    UserAdmin(User, admin.site).save_model(request, target, form, True)
    target.refresh_from_db()
    assert (target.username, target.first_name, target.access_status, target.restriction_reason) == (
        "fx-u-stale-profile-renamed", "Original name", "restricted", "New hold",
    )


def test_enable_refuses_an_account_queued_for_purge():
    from apps.accounts.account_obligations import AccountDeletionPending
    from apps.accounts.staff_account_lifecycle import enable_account

    operator = _operator()
    target = User.objects.create_user("fx-u-departing", is_active=False, deletion_requested_at=timezone.now())
    with pytest.raises(AccountDeletionPending) as refusal:
        enable_account(operator, target.pk)
    assert refusal.value.status_code == 409
    assert refusal.value.detail["code"] == "account_deletion_pending"
    target.refresh_from_db()
    assert not target.is_active
    assert not AuditLog.objects.filter(action="account.enabled", target_id=str(target.pk)).exists()


def test_enable_reserves_an_active_community_seat(monkeypatch):
    from apps.accounts.staff_account_lifecycle import enable_account
    from apps.makerspaces import limits
    from tests.events.checkin_helpers import make_member

    space = Makerspace.objects.create(name="Community cap", slug="fx-u-community-cap")
    target = make_member(space, "fx-u-disabled")
    User.objects.filter(pk=target.pk).update(is_active=False)
    make_member(space, "fx-u-replacement")
    monkeypatch.setattr(limits, "resource_limit", lambda _space, key: 1 if key == "members" else None)
    with pytest.raises(ValidationError) as refusal:
        enable_account(_operator(), target.pk)
    assert refusal.value.status_code == 400 and refusal.value.detail["code"] == "limit_reached"
    target.refresh_from_db()
    assert not target.is_active


def test_control_api_client_uses_original_form_baseline_and_does_not_copy_on_move(settings, monkeypatch):
    import socket
    from cryptography.fernet import Fernet
    from apps.apiclients.admin_clients import ApiClientAdmin
    from apps.apiclients.models import ApiClient
    from apps.apiclients.services import sync_makerspace_origins

    def public_smtp_dns(host, port, *, type):
        assert host in {"old.example.test", "new.example.test", "b.example.test"}
        return [(socket.AF_INET, type, socket.IPPROTO_TCP, "", ("8.8.8.8", port))]

    monkeypatch.setattr("apps.integrations.smtp_validation.socket.getaddrinfo", public_smtp_dns)
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    operator = _operator()
    a = Makerspace.objects.create(name="Origin", slug="fx-u-client-origin", smtp_host="old.example.test",
                                 telegram_group_chat_id="-1001")
    b = Makerspace.objects.create(name="Destination", slug="fx-u-client-destination", smtp_host="b.example.test",
                                 telegram_group_chat_id="-2002")
    client = ApiClient(label="Original", makerspace=a, allowed_origins=["https://client.example.test"])
    client.set_secret("test-secret")
    client.save()
    sync_makerspace_origins(a)
    request = RequestFactory().post("/control/apiclients/")
    request.user = operator
    control = ApiClientAdmin(ApiClient, admin.site)
    form_type = control.get_form(request, client)
    baseline = form_type(instance=client).initial["edit_baseline"]
    Makerspace.objects.filter(pk=a.pk).update(smtp_host="new.example.test")

    def submit(makerspace_id, baseline, label):
        client.refresh_from_db()
        form = form_type(instance=client, data={
            "edit_baseline": baseline, "makerspace": makerspace_id, "label": label, "is_active": "on",
            "allowed_origins": '["https://client.example.test"]', "smtp_host": "old.example.test",
            "telegram_group_chat_id": a.telegram_group_chat_id,
        })
        assert form.is_valid(), form.errors
        control.save_model(request, form.save(commit=False), form, True)

    submit(a.pk, baseline, "Renamed")
    a.refresh_from_db()
    assert a.smtp_host == "new.example.test"
    submit(b.pk, baseline, "Renamed")
    a.refresh_from_db()
    b.refresh_from_db()
    assert (a.cors_allowed_origins, b.cors_allowed_origins) == ([], ["https://client.example.test"])
    assert (b.smtp_host, b.telegram_group_chat_id) == ("b.example.test", "-2002")
    changes = AuditLog.objects.filter(action="api_client.updated", target_id=str(client.pk)).order_by("pk")
    assert changes.last().meta["before"] == {"makerspace_id": a.pk, "is_active": True}
    assert changes.last().meta["after"] == {"makerspace_id": b.pk, "is_active": True}
    assert changes.last().meta["settings_fields"] == []


def test_token_limit_preserves_idempotent_replay_and_revocation():
    from apps.apiclients.models_tokens import MAX_ACTIVE_TOKENS, PersonalAccessToken

    target = User.objects.create_user("fx-u-token-owner")
    for number in range(MAX_ACTIVE_TOKENS - 1):
        PersonalAccessToken.issue(user=target, name=f"Existing {number}", scopes=["account:read"],
                                  makerspace=None, days=30, mfa_claims={})
    client = authenticated_client(target)
    url = reverse("auth-access-tokens")
    body = {"name": "Last slot", "scopes": ["account:read"], "expires_in_days": 30}
    response = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="fx-u-last-slot")
    assert response.status_code == 201, response.content
    replay = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="fx-u-last-slot")
    assert replay.status_code == 409 and replay.data["code"] == "token_already_created"
    refusal = client.post(url, body, format="json")
    assert refusal.status_code == 409 and refusal.data["code"] == "token_limit_reached"
    PersonalAccessToken.objects.filter(pk=response.data["id"]).update(revoked_at=timezone.now())
    assert client.post(url, body, format="json").status_code == 201


@pytest.mark.django_db(transaction=True)
def test_concurrent_token_issuance_claims_the_last_slot_once():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections, connections
    from apps.apiclients.models_tokens import MAX_ACTIVE_TOKENS, PersonalAccessToken, TokenLimitReached

    user = User.objects.create_user("fx-u-token-race")
    values = {"user": user, "scopes": ["account:read"], "makerspace": None, "days": 30, "mfa_claims": {}}
    for number in range(MAX_ACTIVE_TOKENS - 1):
        PersonalAccessToken.issue(name=f"Token {number}", **values)
    start = Barrier(2)

    def issue(name):
        close_old_connections()
        try:
            start.wait(timeout=10)
            PersonalAccessToken.issue(name=name, **values)
        except TokenLimitReached as refusal:
            return refusal.status_code, refusal.detail["code"]
        finally:
            connections.close_all()
        return 201, None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(issue, ["Worker A", "Worker B"]))
    assert sorted(results) == [(201, None), (409, "token_limit_reached")]
    assert PersonalAccessToken.objects.filter(user=user, revoked_at=None).count() == MAX_ACTIVE_TOKENS


@pytest.mark.parametrize(("suspended", "quiesced", "refusal_code"), [
    pytest.param(True, False, "space_suspended", id="suspended"),
    pytest.param(False, True, "tenant_migration_quiesced", id="quiesced"),
    pytest.param(True, True, "tenant_migration_quiesced", id="suspended-and-quiesced"),
])
def test_blocked_outbox_work_keeps_its_intent_and_does_not_starve_another_space(
    monkeypatch, suspended, quiesced, refusal_code,
):
    from django.db import transaction

    from apps.core.lock_order import lock_makerspaces
    from apps.integrations import notification_tasks
    from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.tenant_migration.source_gate_helpers import close_gate

    blocked = Makerspace.objects.create(name="Blocked", slug="fx-u-outbox-blocked")
    online = Makerspace.objects.create(name="Online", slug="fx-u-outbox-online")
    person = User.objects.create_user("fx-u-outbox-person")
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    original_schedule = now - timedelta(minutes=1)

    def envelope(space, number, *, available_at=None):
        return NotificationEnvelope(makerspace=space, recipient=person, feature="members", event="test",
                                    audience="member", source_kind="fx-u.test", dedup_key=f"fx-u:{number}",
                                    available_at=available_at)

    blocked_rows = NotificationEnvelope.objects.bulk_create([
        envelope(blocked, number, available_at=original_schedule) for number in range(201)
    ])
    active = envelope(online, 201)
    active.save()
    if suspended:
        Makerspace.objects.filter(pk=blocked.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    if quiesced:
        close_gate(blocked, _operator())
    transport = Mock()
    defer = Mock(wraps=notification_tasks._defer_failed_envelope)

    def ensure(row, **_more):
        with transaction.atomic():
            lock_makerspaces((row.makerspace_id,), role="write", pii_tenants=())
            NotificationDelivery.objects.get_or_create(
                envelope=row, makerspace_id=row.makerspace_id, channel="in_app", target_key="in_app",
            )

    def send(pk):
        row = NotificationDelivery.objects.get(pk=pk)
        with boundary_tenant_write(row.makerspace_id):
            transport(row.makerspace_id)
            with transaction.atomic():
                lock_makerspaces((row.makerspace_id,), role="write", pii_tenants=())
                NotificationDelivery.objects.filter(pk=pk, makerspace_id=row.makerspace_id).update(
                    state="delivered", attempt_count=1,
                )

    monkeypatch.setattr("apps.integrations.notification_cutover.sending_allowed", lambda: True)
    monkeypatch.setattr("apps.integrations.notification_outbox.ready", lambda _: True)
    monkeypatch.setattr("apps.integrations.notification_delivery.ensure_deliveries", ensure)
    monkeypatch.setattr("apps.integrations.notification_delivery.fallback_if_exhausted", lambda _: None)
    monkeypatch.setattr("apps.integrations.notification_delivery.send", send)
    monkeypatch.setattr("apps.integrations.operation_failure_policy.sweep", lambda: None)
    monkeypatch.setattr("apps.integrations.notification_ingress.recover", lambda *_rest: None)
    monkeypatch.setattr("apps.integrations.notification_media.cleanup_grants", lambda **_more: None)
    monkeypatch.setattr(notification_tasks, "_defer_failed_envelope", defer)
    monkeypatch.setattr(notification_tasks.deliver_envelope, "delay", notification_tasks.deliver_envelope.run)
    notification_tasks.deliver_envelope(blocked_rows[0].pk)
    notification_tasks.sweep_notification_outbox()
    notification_tasks.sweep_notification_outbox()
    defer.assert_called_once()
    attempted, refusal = defer.call_args.args
    assert (attempted.pk, refusal.code) == (blocked_rows[0].pk, refusal_code)
    transport.assert_called_once_with(online.pk)
    active.refresh_from_db()
    blocked_rows[0].refresh_from_db()
    assert active.processed_at == now
    assert blocked_rows[0].available_at == (original_schedule if quiesced else now + timedelta(minutes=5))
    assert NotificationEnvelope.objects.filter(makerspace=blocked, processed_at=None).count() == 201
    assert NotificationDelivery.objects.filter(makerspace=blocked).count() == 0


def test_overdue_rechecks_after_discovery_and_repairs_stale_restrictions(billing_world, monkeypatch):
    from apps.managed_hosting import billing
    from apps.managed_hosting.models import PlatformHostingBillingSettings
    from apps.space_controls.models import SpaceControlState
    from apps.space_controls.services_access import set_read_only

    world = billing_world
    settings = PlatformHostingBillingSettings.load()
    settings.auto_enforce_enabled, settings.grace_days = True, 0
    settings.save(update_fields=["auto_enforce_enabled", "grace_days"])
    real_reconcile = billing._reconcile_overdue

    def settle_before_lock(space_id, today, **options):
        billing.record_payment(world.operator, world.invoice.pk, method="cash", reference="fx-u-race",
                               received_on=today)
        return real_reconcile(space_id, today, **options)

    monkeypatch.setattr(billing, "_reconcile_overdue", settle_before_lock)
    assert billing.enforce_overdue(world.invoice.due_on + timedelta(days=1)) == 0
    assert not SpaceControlState.objects.filter(makerspace=world.space, read_only_at__isnull=False).exists()
    monkeypatch.setattr(billing, "_reconcile_overdue", real_reconcile)
    set_read_only(None, world.space.pk, billing.OVERDUE_REASON, source=SpaceControlState.ReadOnlySource.PAYMENT_OVERDUE)
    assert billing.enforce_overdue(world.invoice.due_on + timedelta(days=1)) == 0
    assert SpaceControlState.objects.get(makerspace=world.space).read_only_at is None


@pytest.mark.parametrize("provider", ["stripe", "razorpay"])
def test_terminal_invoice_clears_and_closes_checkout(billing_world, provider, monkeypatch,
                                                     django_capture_on_commit_callbacks):
    from apps.managed_hosting import billing, online
    from apps.managed_hosting.models import HostingInvoice

    world = billing_world
    HostingInvoice.objects.filter(pk=world.invoice.pk).update(provider=provider, provider_session_id="stored-handle")
    close = Mock(return_value=True)
    monkeypatch.setattr(online, f"_{provider}_close", close)
    with django_capture_on_commit_callbacks(execute=True):
        if provider == "stripe":
            result = billing.void(world.operator, world.invoice.pk, "Invoice canceled")
            assert result.status == "void"
        else:
            result = billing.record_payment(world.operator, world.invoice.pk, method="cash", reference="fx-u-cash",
                                            received_on=timezone.localdate(), close_open_page=True)
            assert result.status == "paid"
    assert result.provider_session_id == ""
    assert close.call_count == 1 and close.call_args.args[1] == "stored-handle"


def test_archived_quiz_exposes_only_owners_attempt_history():
    from tests.accounts.account_factories import make_staff
    from tests.events.checkin_helpers import make_member
    from tests.forms_quiz.test_quiz_endpoints import FEATURES, MODULE_KEYS, attempt, create, live_space, url

    space = live_space("fx-u-quiz", MODULE_KEYS, features=FEATURES)
    manager = authenticated_client(make_staff(space, username="fx-u-quiz-manager"))
    owner = authenticated_client(make_member(space, "fx-u-owner"))
    other = authenticated_client(make_member(space, "fx-u-other"))
    quiz = create(manager, space)
    pk = quiz["id"]
    answer = {"c1": {"option_id": "b"}, "y1": True}
    assert attempt(owner, space, pk, answer).status_code == 201
    assert manager.post(url("admin-quiz-archive", space, pk)).status_code == 200
    listing = owner.get(url("member-quizzes", space))
    assert listing.status_code == 200 and listing.data["results"][0]["archived"] is True
    history = owner.get(url("member-quiz-attempts", space, pk))
    assert history.status_code == 200 and history.data["archived"] is True
    assert len(history.data["results"]) == 1
    for response in (other.get(url("member-quiz-attempts", space, pk)),
                     owner.get(url("member-quiz", space, pk)), attempt(owner, space, pk, answer)):
        assert response.status_code == 404 and response.data["code"] == "not_found"


def test_refuses_overlapping_unbounded_repeats():
    from apps.forms_schema.pattern_safety import is_safe_pattern

    assert not is_safe_pattern(r"\d*\d*\d*x")
    assert not is_safe_pattern(r"(\d*)(\d*)x")
    assert is_safe_pattern(r"[A-Z]{2}\d{1,6}")
    assert is_safe_pattern(r"\s*[A-Za-z]+\s*")


@pytest.mark.parametrize("account_fields", [{"is_active": False}, {"deletion_requested_at": "now"}])
def test_social_standing_is_checked_before_verified_email_links(account_fields):
    from apps.accounts.models_social import SocialIdentity
    from apps.accounts.services_social_identity import SocialResolutionError, resolve_social_identity

    fields = {key: timezone.now() if value == "now" else value for key, value in account_fields.items()}
    user = User.objects.create_user("fx-u-social", email="fx-u-social@example.test",
                                   email_verified_at=timezone.now(), **fields)
    with pytest.raises(SocialResolutionError) as refusal:
        resolve_social_identity(provider="google", claims={"sub": "person", "email": user.email,
            "email_verified": True}, surface="member")
    assert (refusal.value.status_code, refusal.value.code) == (403, "access_denied")
    assert not SocialIdentity.objects.filter(user=user).exists()


def test_hosting_payment_and_void_refuse_unknown_invoice():
    from apps.managed_hosting import billing

    # The service must stay typed if retention removes an invoice after the view lookup.
    operator = _operator()
    from unittest.mock import patch
    with patch.object(billing, "require_plans_enabled"):
        with pytest.raises(NotFound) as void:
            billing.void(operator, 99999, "Test invoice")
        with pytest.raises(NotFound) as pay:
            billing.record_payment(operator, 99999, method="cash", reference="absent", received_on=timezone.localdate())
    assert (void.value.status_code, void.value.get_codes()) == (404, "not_found")
    assert (pay.value.status_code, pay.value.get_codes()) == (404, "not_found")
