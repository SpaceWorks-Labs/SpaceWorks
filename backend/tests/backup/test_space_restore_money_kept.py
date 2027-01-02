"""Money recorded after the restore point, and types an old backup lacks, survive (B16 F2, F3).

Needs PostgreSQL 16 (append-only triggers, deferred keys).
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.db import transaction
from django.utils import timezone

from apps.backup.space_restore_apply import apply_space_restore
from apps.backup.space_restore_plan import file_name
from apps.backup.space_restore_preview import compute_preview
from apps.boxes.models import QrCode
from apps.core.lock_order import lock_makerspace
from apps.events.models import Event
from apps.payments.models import LedgerEntry, PaymentClaim
from apps.shop.models import ShopCashSession
from tests.backup.space_restore_helpers import build_space_archive, charge, make_user, seed_space
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def _apply(space, archive):
    with transaction.atomic():
        return apply_space_restore(lock_makerspace(space.pk, role="lock_only"), archive)


def test_ledger_claims_and_cash_recorded_later_stay_and_are_listed(tmp_path):
    with enabled_encryption():
        member = make_user("money-member")
        space, _request = seed_space("money-kept", member)
        payment = charge(space, member)
        archive = build_space_archive(space, tmp_path / "archive")
        newer = Event.objects.create(makerspace=space, title="After backup", created_by=member,
                                     starts_at=timezone.now() + timedelta(days=2),
                                     ends_at=timezone.now() + timedelta(days=2, hours=1))
        entry = LedgerEntry.objects.create(
            makerspace=space, kind="expense", domain="general", category="other_expense", method="cash",
            account="cash", description="Hall rent", amount=Decimal("40.00"), currency="usd",
            entry_date=date.today(), event=newer, created_by=member)
        claim = PaymentClaim.objects.create(
            makerspace=space, payment=payment, reference="B16-1", method="bank_transfer", amount=payment.amount,
            currency=payment.currency, paid_on=date.today())
        till = ShopCashSession.objects.create(makerspace=space, opened_by=member, opening_float=Decimal("10.00"))

        preview = compute_preview(space, archive)
        listed = {(row["model"], row["pk"]) for row in preview["money_after_restore_point"]}
        assert {("payments.LedgerEntry", str(entry.pk)), ("payments.PaymentClaim", str(claim.pk)),
                ("shop.ShopCashSession", str(till.pk))} <= listed
        assert {"label": "payments.LedgerEntry", "name": "Ledger entries", "live": 1, "returned": 0} in preview["money_kept"]
        assert preview["blocked"] is False and preview["references_cleared"]["payments.LedgerEntry.event"] == 1

        _apply(space, archive)
        entry.refresh_from_db()
        assert entry.event_id is None and entry.amount == Decimal("40.00")
        assert PaymentClaim.objects.filter(pk=claim.pk).exists() and ShopCashSession.objects.filter(pk=till.pk).exists()
        assert not Event.objects.filter(pk=newer.pk).exists()


def test_a_record_type_missing_from_the_backup_keeps_its_live_rows(tmp_path):
    with enabled_encryption():
        member = make_user("old-backup-member")
        space, _request = seed_space("old-backup", member)
        archive = build_space_archive(space, tmp_path / "archive")
        (archive.root / "tenant" / file_name("boxes.QrCode")).unlink()
        live = set(QrCode.objects.filter(makerspace=space).values_list("pk", flat=True))
        assert live
        preview = compute_preview(space, archive)
        assert {"label": "boxes.QrCode", "name": "Qr codes", "live": len(live)} in preview["not_in_backup"]
        assert "boxes.QrCode" not in {row["label"] for row in preview["models"]}
        _apply(space, archive)
        assert set(QrCode.objects.filter(makerspace=space).values_list("pk", flat=True)) == live
