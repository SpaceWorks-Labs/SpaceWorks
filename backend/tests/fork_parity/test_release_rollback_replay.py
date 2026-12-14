"""Exercise rollback comparison and replay on the restored database state."""

from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy
from urllib.parse import parse_qs, urlsplit

from django.db import connection, transaction
from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from apps.apiclients.models import ApiClient
from apps.apiclients.models_tokens import OAuthConsent
from apps.audit.models import AuditLog
from apps.backup.models import DeploymentRecoveryState
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models import Payment, Refund
from tests.accounts.account_factories import make_staff
from tests.api_r2.test_person_credentials import REDIRECT, _bearer, _query, _register
from tests.payments.test_refunds import paid_deposit
from tests.return_helpers import authenticated_client
from tests.tenant_migration.source_gate_helpers import make_space


INSTALLER = Path(__file__).resolve().parents[3] / "scripts/installer"
BACKUP = "pre-update-20261214T010203Z-12.sql.gz"
pytestmark = pytest.mark.django_db


@pytest.fixture
def tools():
    if not INSTALLER.is_dir():
        pytest.skip("Requires the host installer source.")
    return runpy.run_path(str(INSTALLER / "rollback-state.py")), runpy.run_path(str(INSTALLER / "rollback_apply.py"))


def test_revocation_and_restriction_survive_restoring_the_backup(tools):
    state, replay = tools
    space = make_space("rollback-access")
    staff = make_staff(space, username="rollback-staff", role_slug="inventory_manager")
    borrower = make_staff(space, username="rollback-borrower", role_slug="handover")
    unaffected = make_staff(space, username="rollback-unaffected", role_slug="handover")
    membership = MakerspaceMembership.staff_tracks.get(user=staff)
    original_generation = DeploymentRecoveryState.load().auth_generation
    with connection.cursor() as cursor:
        before = state["snapshot"](cursor)
        with transaction.atomic():
            membership.status = "revoked"
            membership.revoked_at = timezone.now()
            membership.save(update_fields=["status", "revoked_at"])
            borrower.access_status = "suspended"
            borrower.restriction_reason = "Staff review"
            borrower.save(update_fields=["access_status", "restriction_reason"])
            report = state["compare"](cursor, before, BACKUP)
            transaction.set_rollback(True)  # The dump contains the rows as they were before these writes.
        membership.refresh_from_db()
        borrower.refresh_from_db()
        assert (membership.status, borrower.access_status) == ("active", "active")
        replay["apply"](cursor, report)
    membership.refresh_from_db()
    borrower.refresh_from_db()
    assert (membership.status, borrower.access_status, borrower.restriction_reason) == (
        "revoked", "suspended", "Staff review",
    )
    assert MakerspaceMembership.staff_tracks.get(user=unaffected).status == "active"
    assert DeploymentRecoveryState.load().auth_generation != original_generation
    assert AuditLog.objects.filter(action="rollback.authority_replayed", meta__backup=BACKUP).count() == 2


def test_provider_refund_becomes_open_reconciliation_after_restore(tools):
    state, replay = tools
    space = make_space("rollback-refund")
    staff = make_staff(space, username="rollback-finance")
    payment = paid_deposit(space, staff, amount="12.00")
    with connection.cursor() as cursor:
        before = state["snapshot"](cursor)
        with transaction.atomic():
            refund = Refund.objects.create(payment=payment, amount=Decimal("3.00"), currency="usd",
                                           provider=Refund.Provider.STRIPE, status=Refund.Status.SUCCEEDED,
                                           external_refund_id="re_after_update", settled_at=timezone.now(),
                                           created_by=staff)
            report = state["compare"](cursor, before, BACKUP)
            transaction.set_rollback(True)
        replay["apply"](cursor, report)
        replay["apply"](cursor, report)
    item, = report["reconciliation"]
    assert (item["table"], item["id"], item["row"]["external_refund_id"], item["status"]) == (
        "payments_refund", refund.pk, "re_after_update", "open",
    )
    entry = AuditLog.objects.get(action="rollback.reconciliation_opened", meta__backup=BACKUP)
    assert (entry.target_type, entry.meta["row_id"], entry.meta["status"]) == ("payments_refund", refund.pk, "open")
    assert not Refund.objects.filter(payment=payment).exists()
    assert Payment.objects.get(pk=payment.pk).status == Payment.Status.PAID_ONLINE


def issue_oauth_tokens(app, person, scope):
    verifier, query = _query(app, scope=scope)
    consent = authenticated_client(person).post(f"/api/v1/auth/oauth/authorize?{query}", {"allow": True}, format="json")
    assert consent.status_code == 200, consent.content
    code = parse_qs(urlsplit(consent.json()["redirect_to"]).query)["code"][0]
    response = APIClient().post("/api/v1/oauth/token/", {
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
        "client_id": app["client_id"], "client_secret": app["client_secret"], "code_verifier": verifier,
    })
    assert response.status_code == 200, response.content
    return response.json()


@pytest.mark.parametrize("revoked_token", ["access_token", "refresh_token"])
def test_rollback_reapplies_individual_oauth_revocations_with_consent_intact(tools, revoked_token):
    state, replay = tools
    space = make_space("rollback-oauth")
    staff = make_staff(space, username="rollback-oauth-staff", role_slug="inventory_manager")
    other = make_staff(space, username="rollback-oauth-other", role_slug="handover")
    registration = _register(space, allowed_scopes=["account:read", "staff:read"])
    assert registration.status_code == 201, registration.content
    app = registration.json()
    tokens = issue_oauth_tokens(app, staff, "account:read staff:read")
    other_tokens = issue_oauth_tokens(app, other, "account:read")
    probe = "/api/v1/member/organizations/"
    assert _bearer(tokens["access_token"]).get(probe).status_code == 200

    with connection.cursor() as cursor:
        baseline = state["snapshot"](cursor)
        with transaction.atomic():
            revoked = APIClient().post("/api/v1/oauth/revoke/", {
                "token": tokens[revoked_token], "token_type_hint": revoked_token,
                "client_id": app["client_id"], "client_secret": app["client_secret"],
            })
            assert revoked.status_code == 200, revoked.content
            report = state["compare"](cursor, baseline, BACKUP)
            transaction.set_rollback(True)
        assert _bearer(tokens["access_token"]).get(probe).status_code == 200
        replay["apply"](cursor, report)

    denied = _bearer(tokens["access_token"]).get(probe)
    assert (denied.status_code, denied.json()["code"]) == (401, "authentication_failed")
    refresh = APIClient().post("/api/v1/oauth/token/", {
        "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
        "client_id": app["client_id"], "client_secret": app["client_secret"],
    })
    assert (refresh.status_code, refresh.json()["error"]) == (400, "invalid_grant")
    assert _bearer(other_tokens["access_token"]).get(probe).status_code == 200
    assert OAuthConsent.objects.filter(user=staff, application_id=app["id"]).exists()
    assert any(change["table"] == f"oauth2_provider_{revoked_token.replace('_', '')}" for change in report["authority"])
    assert all(tokens[key] not in json.dumps([baseline, report]) for key in ("access_token", "refresh_token"))


@pytest.mark.parametrize("field", ["secret_encrypted", "previous_secret_encrypted"])
def test_api_client_credential_changes_are_replayed_even_without_a_timestamp_change(tools, field):
    state, replay = tools
    space = make_space("rollback-api-client")
    client = ApiClient.objects.create(label="Changed client", makerspace=space, secret_encrypted=b"original ciphertext")
    unaffected = ApiClient.objects.create(label="Other client", makerspace=space, secret_encrypted=b"unrelated")
    with connection.cursor() as cursor:
        baseline = state["snapshot"](cursor)
        with transaction.atomic():
            ApiClient.objects.filter(pk=client.pk).update(**{field: b"replacement ciphertext"})
            report = state["compare"](cursor, baseline, BACKUP)
            transaction.set_rollback(True)
        replay["apply"](cursor, report)
    assert ApiClient.objects.get(pk=client.pk).is_active is False
    assert ApiClient.objects.get(pk=unaffected.pk).is_active is True
    assert AuditLog.objects.filter(action="rollback.authority_replayed", target_type="apiclients_apiclient",
                                   meta__backup=BACKUP, meta__row_id=client.pk).count() == 1
    assert b"replacement ciphertext".hex() not in json.dumps(report)


@pytest.mark.parametrize("capture_after_backup", [False, True], ids=["partial-refund", "capture-and-partial-refund"])
def test_money_fence_completion_replays_provider_money_once(tools, monkeypatch, capture_after_backup):
    from apps.payments.models import PaymentDocument
    from apps.payments.online_settlement import settle_capture
    from apps.payments.refund_policy import refundable_balance
    from apps.payments.services_refunds import refund_payment
    from tests.l5_local.helpers import switch
    from tests.payments.test_refunds import FakeStripe, refund_url, stripe_space

    state, authority = tools
    money = runpy.run_path(str(INSTALLER / "rollback_money.py"))
    space, staff = stripe_space("rollback-money-replay", monkeypatch, [{"id": "re_after_update", "status": "succeeded"}])
    switch(space, "billing.documents", on=True)
    payment = paid_deposit(space, staff, amount="12.00", status="pending" if capture_after_backup else "paid_online")
    key = "post-update-partial-refund"
    approval = dict(amount=Decimal("3.00"), reason="Approved partial return", actor=staff, idempotency_key=key)
    with connection.cursor() as cursor:
        baseline = state["snapshot"](cursor)
        with transaction.atomic():
            if capture_after_backup:
                locked = Payment.objects.select_for_update().get(pk=payment.pk)
                settle_capture(locked, provider="stripe", capture_id="pi_1", event_id="evt_post_update",
                               minor=1200, currency="usd")
                payment.refresh_from_db()
            original = refund_payment(payment, **approval)
            report = state["compare"](cursor, baseline, BACKUP)
            transaction.set_rollback(True)  # Restore the database snapshot, leaving the provider call in place.

        payment.refresh_from_db()
        assert payment.status == ("pending" if capture_after_backup else "paid_online")
        assert not payment.refunds.exists()
        assert len(FakeStripe.calls) == 1
        authority["apply"](cursor, report)
        assert not payment.refunds.exists()
        digest = sha256(json.dumps(report).encode()).hexdigest()
        money["replay"](cursor, report, digest)
        money["replay"](cursor, report, digest)

    payment.refresh_from_db()
    assert (payment.status, payment.stripe_payment_intent_id) == ("paid_online", "pi_1")
    restored = payment.refunds.get()
    assert (restored.pk, restored.status, restored.amount, restored.external_refund_id, restored.request_key_hash) == (
        original.pk, "succeeded", Decimal("3"), "re_after_update", sha256(key.encode()).hexdigest(),
    )
    assert refundable_balance(payment) == Decimal("9")
    assert refund_payment(payment, **approval).pk == restored.pk
    assert len(FakeStripe.calls) == 1
    denied = authenticated_client(staff).post(refund_url(payment), {"amount": "10.00"}, format="json")
    assert (denied.status_code, denied.json()["code"]) == (400, "refund_exceeds_balance")
    assert len(FakeStripe.calls) == 1
    assert AuditLog.objects.filter(makerspace=space, action="payment.refunded", meta__refund_id=restored.pk).count() == 1
    assert AuditLog.objects.filter(action="rollback.money_reconciliation_applied", meta__backup=BACKUP,
                                   meta__report_sha256=digest).count() == 1
    assert PaymentDocument.objects.filter(payment=payment, kind="credit_note").count() == 1
    if capture_after_backup:
        assert AuditLog.objects.filter(makerspace=space, action="payment.paid_online",
                                       target_id=str(payment.pk)).count() == 1
        assert PaymentDocument.objects.filter(payment=payment, kind="receipt").count() == 1
