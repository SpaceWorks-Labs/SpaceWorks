"""Exercise the rollback watermarks and write guard against PostgreSQL."""

from decimal import Decimal
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.utils import timezone
from oauth2_provider.models import get_access_token_model, get_application_model
import pytest

from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from apps.bookings.models_spaces import BookableSpace
from apps.bookings.models_staff_grants import BookingSpaceStaffGrant
from apps.operations.models_scheduling import PeriodicTaskRun
from apps.payments.models import ManualSettlement, Payment, PaymentDocument, Refund
from tests.accounts.account_factories import make_staff
from tests.payments.test_refunds import paid_deposit
from tests.tenant_migration.source_gate_helpers import make_space


SCRIPT = Path(__file__).resolve().parents[3] / "scripts/installer/rollback_watermarks.py"
BACKUP = "pre-update-20261214T010203Z-12.sql.gz"
pytestmark = pytest.mark.django_db


@pytest.fixture
def gate(monkeypatch):
    if not SCRIPT.is_file():
        pytest.skip("Requires the host installer source.")
    spec = importlib.util.spec_from_file_location("rollback_watermarks", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    census = module.inventory
    selected = {module.AUDIT}

    def track(*models):
        selected.update(("public", model._meta.db_table) for model in models)

    # Keep the real catalog query and guard DDL, limiting the number of witness
    # triggers installed on each run through the disposition matrix.
    monkeypatch.setattr(module, "inventory", lambda cursor: {
        table: columns for table, columns in census(cursor).items() if table in selected
    })
    return module, track


def arm(module, cursor, registry=apps):
    # TestCase keeps FK checks deferred for fixture inserts in this transaction.
    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    return module.arm(cursor, BACKUP, registry)


def assert_refused(module, cursor, checkpoint):
    with pytest.raises(module.PostUpdateActivity) as refusal:
        module.compare(cursor, checkpoint, BACKUP, guarded=True)
    assert type(refusal.value) is module.PostUpdateActivity


def test_clean_checkpoint_and_appended_audit_row(gate):
    module, track = gate
    history = AuditLog.objects.create(action="test.before_update")
    track(AuditLog)
    with connection.cursor() as cursor:
        checkpoint = arm(module, cursor)
        mark = checkpoint["tables"][0]["marks"]
        assert mark["max_id"] == history.id
        module.compare(cursor, checkpoint, BACKUP, guarded=True)
        event = AuditLog.objects.create(action="test.after_update")
        assert event.id > mark["max_id"]
        assert_refused(module, cursor, checkpoint)
    assert AuditLog.objects.filter(pk__in=[event.pk, history.pk]).count() == 2


def test_idle_scheduler_bookkeeping_keeps_the_checkpoint_clean(gate):
    module, track = gate
    track(PeriodicTaskRun)
    with connection.cursor() as cursor:
        checkpoint = arm(module, cursor)
        PeriodicTaskRun.objects.create(name="test-idle-sweep")
        module.compare(cursor, checkpoint, BACKUP, guarded=True)


def test_backup_check_detects_api_client_edit_without_timestamp_change(gate):
    module, track = gate
    space = make_space("rollback-api-client")
    client = ApiClient.objects.create(label="Client", makerspace=space, secret_encrypted=b"original")
    ApiClient.objects.create(label="Other client", makerspace=space, secret_encrypted=b"other")
    track(ApiClient)
    with connection.cursor() as cursor:
        baseline = module.snapshot(cursor, BACKUP)
        ApiClient.objects.filter(pk=client.pk).update(secret_encrypted=b"replacement")
        with pytest.raises(module.PostUpdateActivity):
            module.compare(cursor, baseline, BACKUP)
        after = module.snapshot(cursor, BACKUP)
    before_marks, after_marks = [
        next(item["marks"] for item in state["tables"] if item["relation"][1] == "apiclients_apiclient")
        for state in (baseline, after)
    ]
    assert after_marks["count"] == before_marks["count"]
    assert after_marks["max_id"] == before_marks["max_id"]
    assert after_marks["timestamps"] == before_marks["timestamps"]
    assert after_marks["tuple_versions"] != before_marks["tuple_versions"]
    assert "replacement" not in json.dumps(after)


def provider_refund(payment, actor):
    return Refund.objects.create(
        payment=payment, amount=Decimal("3"), currency="usd", provider="stripe",
        status="succeeded", external_refund_id="re_private", settled_at=timezone.now(), created_by=actor,
    )


@pytest.mark.parametrize("kind", ["refund", "settlement", "credit_note", "provider_link"])
def test_money_write_refuses_without_an_audit_row(gate, kind):
    module, track = gate
    space = make_space("rollback-money-" + kind.replace("_", "-"))
    actor = make_staff(space, username="rollback-finance")
    status = Payment.Status.PAID_OFFLINE if kind == "settlement" else Payment.Status.PAID_ONLINE
    if kind == "provider_link":
        status = Payment.Status.PENDING
    payment = paid_deposit(space, actor, status=status)
    refund = provider_refund(payment, actor) if kind == "credit_note" else None
    track({"refund": Refund, "settlement": ManualSettlement,
           "credit_note": PaymentDocument, "provider_link": Payment}[kind])
    with connection.cursor() as cursor:
        checkpoint = arm(module, cursor)
        audit_count = AuditLog.objects.count()
        if kind == "refund":
            written = provider_refund(payment, actor)
        elif kind == "settlement":
            written = ManualSettlement.objects.create(
                payment=payment, method="cash", reference="Register 4", received_at=timezone.now(),
                amount=payment.amount, currency=payment.currency, recorded_by=actor,
            )
        elif kind == "credit_note":
            written = PaymentDocument.objects.create(
                makerspace=space, payment=payment, refund=refund, sequence=23, number="CN-23",
                kind="credit_note", payer_label="Borrower", payer_type="member",
                amount=refund.amount, currency=refund.currency, money_at=refund.settled_at,
                issuer={"name": "Rollback space"}, lines=[{"label": "Deposit refund", "quantity": "1",
                    "unit_amount": str(refund.amount), "total": str(refund.amount)}],
            )
        else:
            Payment.objects.filter(pk=payment.pk).update(external_order_id="order_private")
            written = payment
        assert AuditLog.objects.count() == audit_count
        assert_refused(module, cursor, checkpoint)
    written.refresh_from_db()
    assert "re_private" not in json.dumps(checkpoint)
    assert "order_private" not in json.dumps(checkpoint)


def test_booking_resource_revoke_without_an_audit_row(gate):
    module, track = gate
    space = make_space("rollback-resource")
    staff = make_staff(space, username="rollback-resource-staff")
    room = BookableSpace.objects.create(makerspace=space, name="Room")
    grant = BookingSpaceStaffGrant.objects.create(
        makerspace=space, user=staff, space=room, permissions=[],
    )
    track(BookingSpaceStaffGrant)
    with connection.cursor() as cursor:
        checkpoint = arm(module, cursor)
        audit_count = AuditLog.objects.count()
        BookingSpaceStaffGrant.objects.filter(pk=grant.pk).update(revoked_at=timezone.now())
        assert AuditLog.objects.count() == audit_count
        assert_refused(module, cursor, checkpoint)
    grant.refresh_from_db()
    assert grant.revoked_at is not None


def test_oauth_token_delete_without_an_audit_row(gate):
    module, track = gate
    space = make_space("rollback-oauth")
    staff = make_staff(space, username="rollback-oauth-staff")
    application = get_application_model().objects.create(
        name="Calendar", client_type="confidential", authorization_grant_type="authorization-code",
    )
    tokens = get_access_token_model()
    token = tokens.objects.create(
        application=application, user=staff, token="private-oauth-proof", expires=timezone.now(),
    )
    token_id = token.pk
    track(tokens)
    with connection.cursor() as cursor:
        checkpoint = arm(module, cursor)
        audit_count = AuditLog.objects.count()
        token.delete()
        assert AuditLog.objects.count() == audit_count
        assert_refused(module, cursor, checkpoint)
    assert not tokens.objects.filter(pk=token_id).exists()
    assert "private-oauth-proof" not in json.dumps(checkpoint)


def test_new_classified_table_has_a_watermark_and_refuses_transient_writes(gate):
    module, track = gate
    model = SimpleNamespace(_meta=SimpleNamespace(
        managed=True, proxy=False, swapped=False, db_table="payments_future_charge",
    ))
    registry = SimpleNamespace(get_models=lambda **kwargs: [AuditLog, model])
    with connection.cursor() as cursor:
        initial = module.snapshot(cursor, BACKUP)
        cursor.execute("CREATE TABLE public.payments_future_charge (id bigint PRIMARY KEY, updated_at timestamptz)")
        track(model)
        assert_refused(module, cursor, initial)
        with pytest.raises(module.PostUpdateActivity):
            arm(module, cursor)
        checkpoint = arm(module, cursor, registry)
        item = next(item for item in checkpoint["tables"] if item["relation"][1] == model._meta.db_table)
        assert item["marks"] == {"count": 0, "max_id": None, "tuple_versions": None,
                                 "timestamps": {"updated_at": None}}
        cursor.execute("INSERT INTO public.payments_future_charge VALUES (1, now())")
        cursor.execute("DELETE FROM public.payments_future_charge WHERE id = 1")
        assert module.snapshot(cursor, BACKUP) == checkpoint
        assert_refused(module, cursor, checkpoint)
