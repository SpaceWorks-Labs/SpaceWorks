"""Round 11 lane ``mk`` shape 3 (decision 760): the SPACE's local day (``to_local(space, now).date()``) and date maths.

Maintenance schedules carry a calendar ``next_due`` date and are overdue by the space's own day, not the
server's (decision 220(d)). The persisted ``mk_world`` space is New York; each witness stores ``next_due`` on
the scenario day or the day after it and runs the REAL function with the clock one microsecond before and at
the next LOCAL midnight (``end``), where the space-local date turns. A UTC implementation turns at the UTC
midnight instead (an hour earlier or later), so the two instants separate it from the contract. Date-only
helpers (financial year, birth date, grace window) are compared with arithmetic literals.
"""
from datetime import UTC, date, timedelta
from types import SimpleNamespace

from tests.census.adapters.d04_callables import callable_case
from tests.census.round10_expiry_census_D04 import freeze
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def machine_for(world):
    from apps.machines.models import Machine, MachineType
    kind = fill(MachineType, world.ctx, makerspace=world.space, name="Census type", slug="census-type")
    return fill(Machine, world.ctx, makerspace=world.space, machine_type=kind, name="Census machine")


def schedule_for(machine, next_due, **extra):
    from apps.maintenance.models import MaintenanceSchedule
    return MaintenanceSchedule.objects.create(machine=machine, description="census", interval_days=7,
                                              next_due=next_due, **extra)


def view_clock(patch, module, at):
    """Pin only the view module's ``timezone.now`` (the JWT and middleware keep the real clock)."""
    patch.setattr(module, "timezone", SimpleNamespace(now=lambda: at, localdate=lambda: at.date()))


def rows(response):
    data = response.json()
    return data["results"] if isinstance(data, dict) and "results" in data else data


def http_world(case):
    from django.urls import reverse
    world = mk_world(case)
    machine = machine_for(world)
    base = {"makerspace_id": world.space.pk, "machine_id": machine.pk}
    return world, machine, world.base.clients["browser"], reverse("admin-maintenance-schedule-list-create", kwargs=base)


def schedule_list(case, invoke, patch):
    """``MaintenanceScheduleListCreateView.get``: ``overdue`` turns True when the space-local date reaches ``next_due``."""
    from apps.maintenance import views_schedules
    world, machine, client, url = http_world(case)
    schedule_for(machine, case.date + DAY)  # due from the midnight that starts the next local day
    for at, overdue in ((case.bounds[1] - EDGE, False), (case.bounds[1], True), (case.bounds[1] + EDGE, True)):
        view_clock(patch, views_schedules, at)
        response = client.get(url)
        assert response.status_code == 200, response.content
        assert [row["overdue"] for row in rows(response)] == [overdue], at


def schedule_create(case, invoke, patch):
    """``MaintenanceScheduleListCreateView.post``: the created schedule is overdue by the same local-day rule."""
    from apps.maintenance import views_schedules
    world, machine, client, url = http_world(case)
    for at, overdue in ((case.bounds[1] - EDGE, False), (case.bounds[1], True)):
        view_clock(patch, views_schedules, at)
        response = client.post(url, {"description": "census", "interval_days": 7, "next_due": (case.date + DAY).isoformat()},
                               format="json")
        assert response.status_code == 201, response.content
        assert response.json()["overdue"] is overdue, at


def schedule_patch(case, invoke, patch):
    """``MaintenanceScheduleDetailView.patch``: an edit answers the overdue flag for the space-local day."""
    from django.urls import reverse
    from apps.maintenance import views_schedules
    world, machine, client, _ = http_world(case)
    row = schedule_for(machine, case.date + DAY)
    for at, overdue in ((case.bounds[1] - EDGE, False), (case.bounds[1], True)):
        view_clock(patch, views_schedules, at)
        response = client.patch(reverse("admin-maintenance-schedule-detail", kwargs={"pk": row.pk}),
                                {"description": "census edit"}, format="json")
        assert response.status_code == 200, response.content
        assert response.json()["overdue"] is overdue, at


def schedule_deactivate(case, invoke, patch):
    """``MaintenanceScheduleDeactivateView.post``: a deactivated schedule is never overdue, whatever the day."""
    from django.urls import reverse
    from apps.maintenance import views_schedules
    world, machine, client, _ = http_world(case)
    for at in (case.bounds[1] - EDGE, case.bounds[1], case.bounds[1] + EDGE):
        row = schedule_for(machine, case.date - DAY)
        view_clock(patch, views_schedules, at)
        response = client.post(reverse("admin-maintenance-schedule-deactivate", kwargs={"pk": row.pk}), {}, format="json")
        assert response.status_code == 200, response.content
        assert response.json()["overdue"] is False and response.json()["is_active"] is False, at


def overdue_list(case, invoke, patch):
    """``OverdueMaintenanceListView.get_queryset``: overdue is ``next_due <= local today``, so a schedule due on the
    next local day is listed from the midnight that starts it; one due the day after never is at these instants."""
    from django.urls import reverse
    from apps.maintenance import views_overdue
    world, machine, client, _ = http_world(case)
    due = schedule_for(machine, case.date + DAY)
    schedule_for(machine, case.date + 2 * DAY)
    url = reverse("admin-maintenance-overdue", kwargs={"makerspace_id": world.space.pk})
    for at, listed in ((case.bounds[1] - EDGE, []), (case.bounds[1], [due.pk]), (case.bounds[1] + EDGE, [due.pk])):
        view_clock(patch, views_overdue, at)
        response = client.get(url)
        assert response.status_code == 200, response.content
        assert [row["id"] for row in rows(response)] == listed, at


def overdue_service(case, invoke, patch):
    """``overdue_schedules``: with a space the day is its local day and overdue is ``next_due <= today``, so the
    next-day schedule joins at local midnight and the one after it is not overdue at any probed instant."""
    from apps.maintenance import services_workflows
    world = mk_world(case)
    machine = machine_for(world)
    today = schedule_for(machine, case.date + DAY)
    schedule_for(machine, case.date + 2 * DAY)
    schedule_for(machine, case.date + 3 * DAY)
    for at, listed in ((case.bounds[1] - EDGE, set()), (case.bounds[1], {today.pk}), (case.bounds[1] + EDGE, {today.pk})):
        freeze(patch, at)
        patch.setattr(services_workflows, "timezone", SimpleNamespace(now=lambda at=at: at, localdate=lambda at=at: at.date()))
        assert {row.pk for row in invoke(makerspace=world.space)} == listed, at


def due_filter(case, invoke, patch):
    """``due_queryset``: calendar overdue is ``next_due <= today`` - the due day itself counts, the day after it does not."""
    from apps.maintenance.models import MaintenanceSchedule
    world = mk_world(case)
    machine = machine_for(world)
    before, same, after = (schedule_for(machine, case.date + shift) for shift in (-DAY, timedelta(0), DAY))
    got = {row.pk for row in invoke(MaintenanceSchedule.objects.filter(machine=machine), case.date)}
    assert got == {before.pk, same.pk}
    assert {row.pk for row in invoke(MaintenanceSchedule.objects.filter(machine=machine), case.date - DAY)} == {
        before.pk}


def hosting_overdue(case, invoke, patch):
    """``overdue_q``: the cut-off is calendar subtraction (leap day, month and year ends) from the given date."""
    for grace in (0, 1, 7, 30):
        expected = date.fromordinal(case.date.toordinal() - grace)
        assert invoke(case.date, grace) == {"status": "open", "due_on__lt": expected}, grace


def closed_banner(case, invoke, patch):
    """``public_notice``: a reopening date is dropped only once the space-LOCAL date has passed it."""
    from apps.makerspaces import local_time
    world = mk_world(case)
    space = world.space
    space.public_closed_notice, space.public_reopens_on = "Closed for census", case.date
    space.save(update_fields=["public_closed_notice", "public_reopens_on"])
    for at, shown in ((case.bounds[1] - EDGE, case.date.isoformat()), (case.bounds[1], None), (case.bounds[1] + EDGE, None)):
        freeze_module(patch, local_time, at)
        notice = invoke(space)
        assert notice == {"text": "Closed for census", "reopens_on": shown}, at


def financial_years(case, invoke, patch):
    """``fy_presets``: three financial years from the LOCAL day (UTC would be one month ahead on month/year ends)."""
    world = mk_world(case)
    start_month = case.now.astimezone(UTC).month  # the month a UTC clock would be in
    space = world.space
    space.financial_year_start_month = start_month
    space.save(update_fields=["financial_year_start_month"])
    first = case.date.year if case.date.month >= start_month else case.date.year - 1
    expected = []
    for step in range(3):
        year = first - step
        end = date(year + 1, start_month, 1) - DAY
        label = str(year) if year == end.year else f"{year}-{(year + 1) % 100:02d}"
        expected.append({"key": f"fy-{label}", "label": f"FY {label}", "start": date(year, start_month, 1), "end": end})
    assert invoke(space, case.date) == expected
    assert invoke(space, case.now) == expected  # an instant is converted to the local day first


def birth_dates(case, invoke, patch):
    """``parse_birth_date``: not after the space-local today, not before the 120-year floor; the clock default is local."""
    from rest_framework.exceptions import ValidationError
    space, day = mk_world(case).space, case.date

    def refused(value, **kw):
        try:
            invoke(value, **kw)
        except ValidationError:
            return True
        return False
    assert invoke(day.isoformat(), today=day, makerspace=space) == day
    assert refused((day + DAY).isoformat(), today=day, makerspace=space)
    assert invoke(date(day.year - 120, 1, 1).isoformat(), today=day, makerspace=space) == date(day.year - 120, 1, 1)
    assert refused(date(day.year - 121, 12, 31).isoformat(), today=day, makerspace=space)
    tomorrow = (day + DAY).isoformat()
    freeze(patch, case.bounds[1] - EDGE)  # still the scenario day locally (UTC already says tomorrow)
    assert refused(tomorrow, makerspace=space)
    freeze(patch, case.bounds[1])
    assert invoke(tomorrow, makerspace=space) == day + DAY


_WITNESSES = (
    ("maintenance.views_schedules", "MaintenanceScheduleListCreateView.get", schedule_list),
    ("maintenance.views_schedules", "MaintenanceScheduleListCreateView.post", schedule_create),
    ("maintenance.views_schedules", "MaintenanceScheduleDetailView.patch", schedule_patch),
    ("maintenance.views_schedules", "MaintenanceScheduleDeactivateView.post", schedule_deactivate),
    ("maintenance.views_overdue", "OverdueMaintenanceListView.get_queryset", overdue_list),
    ("maintenance.services_workflows", "overdue_schedules", overdue_service),
    ("maintenance.meters", "due_queryset", due_filter),
    ("managed_hosting.billing", "overdue_q", hosting_overdue),
    ("makerspaces.closed_notice", "public_notice", closed_banner),
    ("makerspaces.financial_year", "fy_presets", financial_years),
    ("makerspaces.minors", "parse_birth_date", birth_dates),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _WITNESSES}
DATABASE_CASES = set(CASES) - {key("managed_hosting.billing", "overdue_q")}
