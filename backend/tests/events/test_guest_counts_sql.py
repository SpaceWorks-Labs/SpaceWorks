"""B03 r2 L2 (decision 2299): the guest-count queries filter crew out. Database-free: SQL is captured, not run."""

import pytest
from django.db.models.sql.compiler import SQLCompiler

from apps.events.programme.analytics_extras import arrivals
from apps.operations.related_facts import _attendance, _registrations
from apps.operations.reports_health import _event_rows


@pytest.mark.parametrize("count", [
    lambda event: arrivals(event),
    lambda event: _registrations(event),
    lambda event: _attendance(event),
    lambda event: _event_rows([1], None),
], ids=["arrivals", "registrations", "attendance", "health"])
def test_guest_count_queries_leave_crew_out(monkeypatch, count):
    seen = []

    def capture(compiler, *args, **kwargs):
        sql, params = compiler.as_sql()
        seen.append(sql)
        return iter(())

    monkeypatch.setattr(SQLCompiler, "execute_sql", capture)
    from apps.events.models import Event
    real = Event(pk=1, makerspace_id=1, timezone_name="UTC")
    try:
        count(real)
    except (TypeError, IndexError, KeyError):
        pass  # empty captured results
    assert seen and all("is_crew" in sql for sql in seen if "events_eventregistration" in sql or "checkin" in sql)
