"""Decision 627 / 1027: a reviewed request's default due time is CALENDAR days in the space zone.

``handover_workflow.issue_request`` used ``issued_at + timedelta(days=N)`` (elapsed 24 h steps), which drifts an
hour across a DST change. The sibling paths (direct loans, self-checkout, renewals) use ``add_local_days``.
"""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.evidence.storage import EvidenceValidationResult
from apps.hardware_requests import workflow
from tests.hardware_requests.test_handover_mutation_pins_0120 import issuable

pytestmark = pytest.mark.django_db
NY = ZoneInfo("America/New_York")


@pytest.fixture(autouse=True)
def stored(monkeypatch):
    result = EvidenceValidationResult(size=123, content_type="image/png")
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda evidence, limit: result)


@pytest.mark.parametrize(
    "name, issued_local, days, due_local, elapsed_hours",
    [
        # US spring change: Sun 2026-03-08 02:00 EST -> EDT (23 h day).
        ("spring", datetime(2026, 3, 5, 12, 0, tzinfo=NY), 7, datetime(2026, 3, 12, 12, 0, tzinfo=NY), 7 * 24 - 1),
        # US fall change: Sun 2026-11-01 02:00 EDT -> EST (25 h day).
        ("fall", datetime(2026, 10, 29, 12, 0, tzinfo=NY), 7, datetime(2026, 11, 5, 12, 0, tzinfo=NY), 7 * 24 + 1),
        ("no_change", datetime(2026, 5, 4, 12, 0, tzinfo=NY), 7, datetime(2026, 5, 11, 12, 0, tzinfo=NY), 7 * 24),
    ],
)
def test_default_due_keeps_the_local_wall_time_across_dst(monkeypatch, name, issued_local, days, due_local, elapsed_hours):
    monkeypatch.setattr(timezone, "now", lambda: issued_local)
    space, staff, _product, _box, request, evidence = issuable("r34d-due-" + name, quantity=1, loan_days=days)
    space.timezone, space.opening_hours = "America/New_York", {}
    space.save(update_fields=["timezone", "opening_hours"])
    issued = workflow.issue_request(staff, request, evidence.pk, "handed over")
    assert issued.issued_at == issued_local
    assert issued.return_due_at == due_local, (name, issued.return_due_at, due_local)
    assert issued.return_due_at.astimezone(NY).time() == issued_local.time()
    assert issued.return_due_at.astimezone(UTC) - issued_local.astimezone(UTC) == timedelta(hours=elapsed_hours)
