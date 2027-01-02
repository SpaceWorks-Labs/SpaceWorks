"""The 60-second rule without a database (journeys-fix-r2 F6, r3 F2)."""
from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from django.utils import timezone

from apps.hosting_requests import notifications, verification
from apps.hosting_requests.exceptions import HostingRequestConflict
from apps.hosting_requests.models import HostingRequest


def _first(value):
    """A queryset whose every step returns itself and whose `first()` is `value`."""
    rows = MagicMock()
    for step in ("filter", "order_by", "values_list"):
        getattr(rows, step).return_value = rows
    rows.first.return_value = value
    return rows


@pytest.fixture
def ask(monkeypatch):
    def run(asked_at, delivery=None):
        audits, mails = _first(asked_at), _first(delivery)
        monkeypatch.setattr(verification.AuditLog, "objects", audits)
        monkeypatch.setattr(notifications, "link_mails", lambda _row: mails)
        try:
            verification.refuse_quick_repeat(HostingRequest(pk=7))
        except HostingRequestConflict as refused:
            return refused.detail["code"], audits, mails
        return None, audits, mails
    return run


def test_only_a_link_of_the_last_minute_blocks_the_next_one(ask):
    refusal, audits, _mails = ask(None)
    assert refusal is None
    asked = audits.filter.call_args.kwargs
    assert (asked["action"], asked["target_type"], asked["target_id"]) == (
        "hosting_request.link_resent", "hosting_requests.hostingrequest", "7")
    assert 55 < (timezone.now() - asked["created_at__gt"]).total_seconds() < 65


@pytest.mark.parametrize(("delivery", "refusal"), [
    ("sent", "link_just_sent"), ("sending", "link_just_sent"), ("pending", "link_just_sent"),
    (None, "link_just_sent"),  # saved, but its mail has not been tried yet: this is the double press
    ("failed", None), ("skipped", None),
])
def test_a_link_whose_mail_did_not_leave_blocks_nothing(ask, delivery, refusal):
    asked_at = timezone.now() - timedelta(seconds=5)
    got, _audits, mails = ask(asked_at, delivery)
    assert got == refusal
    # Only the mail of the newest link counts, not a failure from before it.
    mails.filter.assert_called_once_with(created_at__gte=asked_at)
