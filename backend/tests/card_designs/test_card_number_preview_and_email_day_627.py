"""Decision 627: card number previews and the daily card-email cap read the SPACE's clock."""
from datetime import datetime, timezone as utc
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.card_designs import email, numbering

pytestmark = [pytest.mark.area_membership]
NEW_YORK = SimpleNamespace(timezone="America/New_York")


def test_preview_uses_the_local_year_next_number_will_issue(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2025, 1, 1, 4, 30, tzinfo=utc.utc))  # 23:30 31 Dec in NY
    assert numbering.preview(NEW_YORK, "AB", "{PREFIX}-{YYYY}-{SEQ:2}", count=1) == ["AB-2024-01"]
    assert numbering.preview(SimpleNamespace(timezone="Asia/Kolkata"), "AB", "{YY}{SEQ}", count=1) == ["251"]


@pytest.mark.django_db
def test_sent_today_counts_the_space_local_day(monkeypatch):
    from apps.integrations.models import EmailLog
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    space, other = live_space("day627-a", MODULE_KEYS), live_space("day627-b", MODULE_KEYS)
    for row in (space, other):
        row.timezone = "America/New_York"
        row.save(update_fields=["timezone"])
    # New York day 31 Dec 2024 is [05:00Z 31 Dec, 05:00Z 1 Jan).
    stamps = {"before": datetime(2024, 12, 31, 4, 59, 59, tzinfo=utc.utc), "open": datetime(2024, 12, 31, 5, tzinfo=utc.utc),
              "late": datetime(2025, 1, 1, 4, 59, 59, tzinfo=utc.utc), "next": datetime(2025, 1, 1, 5, tzinfo=utc.utc)}
    for name, at in stamps.items():
        for owner, kind in ((space, email.SOURCE_KIND), (space, "other"), (other, email.SOURCE_KIND)):
            row = EmailLog.objects.create(makerspace=owner, to_email=name + "@example.test", subject=name, source_kind=kind)
            EmailLog.objects.filter(pk=row.pk).update(created_at=at)
    monkeypatch.setattr(timezone, "now", lambda: datetime(2025, 1, 1, 4, 30, tzinfo=utc.utc))  # 23:30 local
    assert email.sent_today(space) == 2  # "open" and "late"; the UTC day would have counted "late" and "next"
    monkeypatch.setattr(timezone, "now", lambda: stamps["next"])
    assert email.sent_today(space) == 1
