"""The database keeps a refund on the capture it was made against, not only the model."""
import pytest
from django.db import DatabaseError, transaction

from apps.payments.models import Refund
from tests.payments.test_b14_refund_reversal import _sent

pytestmark = pytest.mark.django_db


def test_a_provider_refund_cannot_be_moved_to_another_capture_past_the_model(monkeypatch):
    _, _, refund = _sent("capture-frozen", monkeypatch)

    with pytest.raises(DatabaseError, match="manual refunds are append-only"), transaction.atomic():
        Refund.objects.filter(pk=refund.pk).update(capture_payment_key="another-capture")

    refund.refresh_from_db()
    assert refund.capture_payment_key == ""
