from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.db import OperationalError, close_old_connections, connections, transaction

from apps.core.db import sqlstate
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.event_payouts import attachment_workflow
from apps.payments.event_payouts.transactions import lock_finance_authority
from tests.return_helpers import make_member, make_space
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor


def test_payee_document_closure_uses_the_upload_retention_snapshot(monkeypatch):
    terminal = datetime(2026, 12, 18, tzinfo=timezone.utc)
    row = SimpleNamespace(
        terminal_financial_at=None, purpose="reimbursement_payee_document", retention_days_snapshot=90,
        version=1, save=Mock(), makerspace=object(), pk=1,
    )
    model = Mock()
    model.objects.select_for_update.return_value.filter.return_value.filter.return_value.order_by.return_value = [row]
    monkeypatch.setattr(attachment_workflow, "FinanceAttachment", model)
    monkeypatch.setattr(attachment_workflow, "record", Mock())

    attachment_workflow.close_binding_locked(
        makerspace_id=1, obligation=object(), terminal_at=terminal,
        reason_code="fully_paid", operation_id=uuid4(),
    )

    assert row.expires_at == terminal + timedelta(days=90)
    assert row.version == 2
    row.save.assert_called_once()


@pytest.mark.django_db(transaction=True)
def test_finance_authority_locks_the_actor_staff_track():
    space = make_space("line-money-finance-lock")
    actor = make_member("line-money-finance-manager", space)
    staff_id = MakerspaceMembership.staff_tracks.get(user=actor, makerspace=space).pk

    def take_staff_lock():
        close_old_connections()
        try:
            with transaction.atomic():
                MakerspaceMembership.staff_tracks.select_for_update(nowait=True).get(pk=staff_id)
        except OperationalError as exc:
            return sqlstate(exc)
        finally:
            connections.close_all()
        return None

    with transaction.atomic():
        lock_finance_authority(actor, space)
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(take_staff_lock).result(timeout=5) == "55P03"
