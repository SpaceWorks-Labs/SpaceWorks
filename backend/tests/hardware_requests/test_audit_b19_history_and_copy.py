"""Audit B19: the newest custody events (F4), the self-checkout photo in the log (F6), per-recipient language (F7)
and translatable refusals (F8)."""
from contextlib import contextmanager
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.hardware_requests import notifications_loans, pickup_windows
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.self_checkout_issue import checkout_tool
from apps.hardware_requests.timeline_service_inventory import build_inventory_chain_of_custody
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.integrations.models_contract import NotificationEnvelope
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.return_helpers import make_accepted_request, make_issued_request, make_member, make_product, make_space

pytestmark = pytest.mark.django_db


def test_a_truncated_chain_of_custody_still_names_the_newest_loan():
    space = make_space("b19-chain")
    staff = make_member("b19-chain-manager", space)
    product = make_product(space)
    loans = []
    for days in (3, 2, 1):
        loan = make_issued_request(space, staff, [(product, 1)])
        HardwareRequest.objects.filter(pk=loan.pk).update(issued_at=timezone.now() - timedelta(days=days))
        loans.append(loan)

    data = build_inventory_chain_of_custody(product, limit=1)

    assert data["truncated"] is True
    assert [event["detail"]["request_id"] for event in data["events"]] == [loans[-1].pk]


def test_the_self_checkout_audit_row_names_the_issue_photo(monkeypatch):
    space, _, actor, product, issue, _ = handout_world(False, monkeypatch)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)

    checkout_tool(space, actor, qr.payload, evidence_id=issue.pk)

    assert AuditLog.objects.get(action="public_tool.checked_out").meta["evidence_id"] == issue.pk


def test_a_withdrawn_notice_is_rendered_for_each_recipient(monkeypatch, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space = make_space("b19-language")
    make_member("b19-language-manager", space)
    request = make_accepted_request(space, make_product(space), 1)
    reader = []

    @contextmanager
    def for_reader(user=None, makerspace=None):
        reader.append(getattr(user, "username", "space"))
        try:
            yield
        finally:
            reader.pop()

    monkeypatch.setattr("config.locale_resolution.override_for", for_reader)
    monkeypatch.setattr(notifications_loans, "gettext", lambda text: f"<{reader[-1] if reader else 'sender'}> {text}")

    notifications_loans.notify_closed(request, "cancelled")

    bodies = {row.recipient.username: row.message_body
              for row in NotificationEnvelope.objects.filter(source_id=str(request.pk)).select_related("recipient")}
    assert request.requester.username in bodies
    for username, body in bodies.items():
        assert f"<{username}>" in body and "<sender>" not in body


def test_a_past_pickup_time_is_refused_in_translatable_words(monkeypatch):
    monkeypatch.setattr(pickup_windows, "gettext", lambda text: f"translated: {text}")
    monkeypatch.setattr(pickup_windows, "feature_enabled", lambda *args: True)

    with pytest.raises(RequestValidationError, match="translated: The pickup window cannot start in the past."):
        pickup_windows.validate_window(make_space("b19-pickup"), timezone.now() - timedelta(days=1), None)
