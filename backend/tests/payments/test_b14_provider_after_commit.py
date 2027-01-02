"""backend-B14 F3: the provider is called only after the settlement committed. PostgreSQL."""

import pytest

from apps.payments.models import Payment
from tests.payments.test_terminal_payment_remediation import native_payment
from tests.payments.test_reconciliation import action_url
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_no_provider_call_runs_inside_the_settlement_transaction(monkeypatch, django_capture_on_commit_callbacks):
    space, manager, row = native_payment("b14-after-commit")
    calls = []
    monkeypatch.setattr("apps.payments.reconciliation_rail.stripe_client.cancel_payment_intent",
                        lambda _source, intent_id: calls.append(intent_id) or True)

    with django_capture_on_commit_callbacks() as callbacks:
        response = authenticated_client(manager).post(action_url(space, row, "waive"))

    assert response.status_code == 200 and calls == []
    row.refresh_from_db()
    assert row.status == Payment.Status.WAIVED

    for callback in callbacks:
        callback()
    assert calls == [row.stripe_payment_intent_id]
