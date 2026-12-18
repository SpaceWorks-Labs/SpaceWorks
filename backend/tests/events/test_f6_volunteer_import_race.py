"""Final audit 0.12.0 (m22): a concurrent event-shift import that loses the unique race skips the row."""
import pytest
from django.db import IntegrityError

from apps.events import volunteer_hours_adapter as adapter
from apps.makerspaces.models import Makerspace, VolunteerHourEntry

pytestmark = pytest.mark.django_db(transaction=True)


def test_integrity_error_on_create_is_skipped_not_raised(monkeypatch):
    makerspace = Makerspace.objects.create(name="f6-vol", slug="f6-vol")
    monkeypatch.setattr(adapter, "volunteer_on", lambda *_: True)
    monkeypatch.setattr(adapter, "module_enabled", lambda *_: True)
    monkeypatch.setattr(adapter, "feature_enabled", lambda *_: True)

    def boom(**kwargs):
        raise IntegrityError("volunteer_entry_source_unique")
    monkeypatch.setattr(VolunteerHourEntry.objects, "create", boom)
    assert adapter.import_verified_hours(None, makerspace) == 0  # no verified rows: a no-op, no 500


def test_imported_event_shift_entry_keeps_description_and_local_day(monkeypatch):
    """Review 684 F1: a stray comment once swallowed ``description=``, importing every entry blank."""
    from datetime import datetime, timezone as dt_timezone
    from types import SimpleNamespace as NS

    from apps.events.contributions.models_shifts import EventContributionHours

    makerspace = Makerspace.objects.create(name="f6-desc", slug="f6-desc", timezone="America/New_York")
    for name in ("volunteer_on", "module_enabled", "feature_enabled"):
        monkeypatch.setattr(adapter, name, lambda *_: True)

    class Rows(list):
        def annotate(self, **expressions):
            return self

        def filter(self, *conditions):
            return self

        def select_related(self, *fields):
            return self

        def order_by(self, *fields):
            return self

    shift = NS(task="Man the front desk " + "x" * 300, starts_at=datetime(2024, 3, 11, 3, 30, tzinfo=dt_timezone.utc))
    row = NS(pk=41, minutes=90, imported_status=None, signup=NS(member_id=7, member=None, shift=shift))
    monkeypatch.setattr(EventContributionHours, "objects", NS(filter=lambda **kwargs: Rows([row])))
    monkeypatch.setattr(adapter, "MakerspaceMembership",
                        NS(objects=NS(filter=lambda **kwargs: NS(values=lambda *fields: [7]))))
    monkeypatch.setattr(adapter.audit, "record", lambda *args, **kwargs: None)
    created = []
    monkeypatch.setattr(VolunteerHourEntry.objects, "create", lambda **kwargs: created.append(kwargs))
    assert adapter.import_verified_hours(None, makerspace) == 1
    assert created[0]["description"] == shift.task[:200] and len(created[0]["description"]) == 200
    assert created[0]["worked_on"].isoformat() == "2024-03-10"  # 23:30 New York, not the UTC 11th
    assert created[0]["source_ref"] == 41 and created[0]["minutes"] == 90
