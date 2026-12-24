"""The 60-second rule without a database (journeys-fix-r2 F6)."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.hosting_requests import verification
from apps.hosting_requests.exceptions import HostingRequestConflict
from apps.hosting_requests.models import HostingRequest


@pytest.mark.parametrize("recent", [True, False])
def test_a_link_sent_less_than_a_minute_ago_blocks_the_next_one(monkeypatch, recent):
    lookup = Mock(return_value=SimpleNamespace(exists=lambda: recent))
    monkeypatch.setattr(verification.AuditLog, "objects", SimpleNamespace(filter=lookup))
    row = HostingRequest(pk=7)
    if recent:
        with pytest.raises(HostingRequestConflict) as refused:
            verification.refuse_quick_repeat(row)
        assert refused.value.detail["code"] == "link_just_sent"
    else:
        verification.refuse_quick_repeat(row)
    asked = lookup.call_args.kwargs
    assert (asked["action"], asked["target_type"], asked["target_id"]) == (
        "hosting_request.link_resent", "hosting_requests.hostingrequest", "7")
    assert 55 < (timezone.now() - asked["created_at__gt"]).total_seconds() < 65
