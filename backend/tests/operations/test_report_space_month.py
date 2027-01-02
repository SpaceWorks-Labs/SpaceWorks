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

    name_column = rows[0].index("product_name")
    assert [row[name_column] for row in rows[1:]] == ["first night"]


@pytest.mark.django_db
def test_an_organization_report_cuts_each_space_at_its_own_midnight():
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace, MakerspaceMembership
    from apps.operations.org_reports import organization_report_data
    from apps.operations.report_registry import report_definition
    from apps.operations.report_scope import combined_report_scope
    from tests.return_helpers import make_space

    spaces = []
    for zone in ZONES:
        space = make_space(f"org-{zone[-4:].lower()}")
        Makerspace.objects.filter(pk=space.pk).update(timezone=zone)
        start, end = midnights(zone)
        for name, at in [("in", start + timedelta(minutes=30)), ("late", end + timedelta(minutes=30))]:
            MakerspaceMembership.objects.create(
                makerspace=space, user=User.objects.create_user(username=f"{space.slug}-{name}"), status="active",
                assigned_role=space.roles.get(slug="member"), activated_at=at)
        spaces.append(space.pk)
    data = organization_report_data(report_definition("member-activity"), combined_report_scope(
        Makerspace.objects.filter(pk__in=spaces)), limit=10, date_range=date_range_from_dates(FIRST, LAST))

    assert [row["rows"][0]["new_members"] for row in data["breakdown"]] == [1, 1]
    assert data["total"]["rows"][0]["new_members"] == 2


def test_the_organization_total_asks_for_each_space_window(monkeypatch):
    from apps.operations import org_report_identity as identity

    asked = []
    windows = {4: midnights(ZONES[0]), 5: midnights(ZONES[1])}
    monkeypatch.setattr(identity, "space_window", lambda date_range, space_id: windows[space_id])
    query = SimpleNamespace(filter=asked.append)
    identity._in_each_window(query, "activated_at", SimpleNamespace(makerspace_ids=(4, 5)), date_range_from_dates(FIRST, LAST))
    for space_id, (start, end) in windows.items():
        assert f"('activated_at__gte', {start!r}), ('activated_at__lt', {end!r}), ('makerspace_id', {space_id})" in str(asked[0])
    assert identity._in_each_window(query, "activated_at", None, None) is query


@pytest.mark.django_db
def test_an_import_after_midnight_is_in_the_row_of_its_local_day():
    from apps.admin_api.models import BulkImportJob
    from apps.makerspaces.models import Makerspace
    from tests.return_helpers import make_space, make_user

    space = make_space("import-day")
    Makerspace.objects.filter(pk=space.pk).update(timezone=ZONES[0])
    start, _end = midnights(ZONES[0])
    job = BulkImportJob.objects.create(makerspace=space, actor=make_user("importer"), mode=BulkImportJob.Mode.values[0])
    BulkImportJob.objects.filter(pk=job.pk).update(created_at=start + timedelta(hours=3))
    rows = reports.report_rows("import-quality", space.pk, date_range=date_range_from_dates(FIRST, LAST))
    assert str(rows[1][0]).startswith("2026-02-01")
