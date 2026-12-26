"""persona-fx-setup r3 F6: a calendar month is cut at the space's own midnights, by every way of asking."""
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from apps.operations import reports
from apps.operations.report_schedule_services import schedule_inputs
from apps.operations.views_report_helpers import date_range_from_dates

ZONES = ["Asia/Kolkata", "America/New_York"]
FIRST, LAST = date(2026, 2, 1), date(2026, 2, 28)


def midnights(zone):
    return tuple(datetime(2026, month, 1, tzinfo=ZoneInfo(zone)) for month in (2, 3))


@pytest.mark.parametrize("zone", ZONES)
def test_the_builder_gets_the_space_midnights(monkeypatch, zone):
    from apps.makerspaces.models import Makerspace

    seen = []
    definition = SimpleNamespace(
        key="most-lent", passes_actor=False, passes_viewer=False, grains=(), platform_only=False,
        builder=lambda: lambda makerspace_id, **kwargs: seen.append(kwargs["date_range"]) or [],
    )
    monkeypatch.setattr(reports, "report_definition", lambda *a, **k: definition)
    monkeypatch.setattr(reports, "require_report_unit_scope", lambda *a: None)
    monkeypatch.setattr(reports, "_authorize_subject", lambda *a: None)
    monkeypatch.setattr(reports, "project_report_output", lambda definition, result: result)
    space = SimpleNamespace(timezone=zone)
    query = SimpleNamespace(filter=lambda **k: SimpleNamespace(first=lambda: space))
    monkeypatch.setattr(Makerspace, "objects", SimpleNamespace(only=lambda *a: query))

    reports.report_rows("most-lent", 7, date_range=date_range_from_dates(FIRST, LAST))

    assert seen[0] == midnights(zone)
    assert seen[0].labels == (FIRST, date(2026, 3, 1))


@pytest.mark.django_db
@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("way", ["download", "schedule"])
def test_a_loan_counts_in_the_month_the_space_lived_it(zone, way):
    from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
    from apps.makerspaces.models import Makerspace
    from tests.return_helpers import make_product, make_space, make_user

    space = make_space("month-edges")
    Makerspace.objects.filter(pk=space.pk).update(timezone=zone)
    space.refresh_from_db()
    start, end = midnights(zone)
    for name, issued_at in [("first night", start + timedelta(minutes=30)),
                            ("next month", end + timedelta(minutes=30))]:
        request = HardwareRequest.objects.create(
            makerspace=space, requester=make_user(f"borrower-{name[0]}"), status="issued", issued_at=issued_at)
        HardwareRequestItem.objects.create(
            request=request, product=make_product(space, name=name), requested_quantity=1,
            accepted_quantity=1, issued_quantity=1)

    if way == "download":
        window = date_range_from_dates(FIRST, LAST)
    else:
        window, _ = schedule_inputs(
            SimpleNamespace(filters={"period": "previous_month"}, report_key="most-lent", makerspace=space),
            datetime(2026, 3, 15, tzinfo=UTC))
    rows = reports.report_rows("most-lent", space.pk, date_range=window)

    assert [row[0] for row in rows[1:]] == ["first night"]
