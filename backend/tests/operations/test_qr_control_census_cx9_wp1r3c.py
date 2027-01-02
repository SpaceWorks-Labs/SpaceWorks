"""Enumerate the actual registered control actions, including first-print freeze."""
import io
import zipfile

import pytest
from django.contrib import admin, messages
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory

from apps.accounts.models import User
from apps.operations.models import QrPrintBatch
from tests.inventory.qr_census_support_cx9_wp1r3c import actions, audit_cursor, rows
from tests.operations.test_qr_batch_census_cx9_wp1r3c import setup

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_print_batches]


def test_all_registered_qr_batch_control_actions_have_a_reviewed_case():
    assert set(admin.site._registry[QrPrintBatch].actions) == {"mark_printed_selected", "download_zip_selected"}


@pytest.mark.parametrize("state", QrPrintBatch.Status.values)
def test_every_registered_control_action_obeys_saved_state_and_has_exact_audit_effect(state):
    space, _, batch, _, _, _, _, _, _ = setup(False, ("qr-print-batch-detail", "GET"))
    operator = User.objects.create_superuser("r3c-control", "r3c-control@example.test", None)
    model_admin = admin.site._registry[QrPrintBatch]
    for name in model_admin.actions:
        QrPrintBatch.objects.filter(pk=batch.pk).update(status=state, printed_at=None)
        request = RequestFactory().post("/control/")
        request.user, request.session = operator, {}
        request._messages = FallbackStorage(request)
        before, cursor = rows(), audit_cursor()
        response = getattr(model_admin, name)(request, QrPrintBatch.objects.filter(pk=batch.pk))
        batch.refresh_from_db()
        if name == "download_zip_selected":
            assert response.status_code == 200
            assert response["Content-Type"] == "application/zip"
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                assert archive.namelist() == ["01-retained-ω.svg"]
            assert rows() == before
            assert list(get_messages(request)) == []
        elif state == "draft":
            assert response is None
            assert (batch.status, batch.printed_at is not None) == ("printed", True)
            assert actions(cursor) == ["qr_print_batch.printed"]
            assert [(message.level, str(message)) for message in get_messages(request)] == [
                (messages.SUCCESS, "Marked 1 QR print batch(es) as printed.")]
        else:
            assert response is None
            assert rows() == before
            notices = list(get_messages(request))
            assert len(notices) == 1
            assert notices[0].level == messages.ERROR
            assert f"Only draft QR print batches can be marked printed (status: {state})." in str(notices[0])
