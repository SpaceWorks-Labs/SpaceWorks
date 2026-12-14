"""Exercise rollback comparison and replay on the restored database state."""

from decimal import Decimal
from pathlib import Path
import runpy

from django.db import connection, transaction
from django.utils import timezone
import pytest

from apps.audit.models import AuditLog
from apps.backup.models import DeploymentRecoveryState
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models import Payment, Refund
from tests.accounts.account_factories import make_staff
from tests.payments.test_refunds import paid_deposit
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
