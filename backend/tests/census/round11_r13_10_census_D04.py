"""Round 13 shard 10 (decisions 832, 898): pure local-calendar helpers and the no-show window.

Every expectation is computed independently with ``zoneinfo`` from the New York scenario day, never from the code under test:

* ``bulk_import_members._date``  imported TEXT is a calendar date, not an instant: ``2024-03-10`` (and the same day at 23:59:59, and the ``dd/mm/yyyy`` / ``dd-mm-yyyy`` spellings)
  parse to exactly that date - the clock-less ``.date()`` never shifts a date across a zone
* ``notification_projections.payment_subject``  a member-facing ``due_date`` is the LOCAL calendar date of ``due_at``: one microsecond before the next local midnight it is the
  scenario day, AT the midnight it is the next local day
* ``reports_tax_gst._row``  the GSTR row ``date`` is the LOCAL date of ``issued_at`` (same two instants)
* ``notifications_job_flow.flag_no_shows``  the member is flagged when the LIMIT-th uncollected job lies inside the last ``NO_SHOW_WINDOW_DAYS`` ELAPSED days (``uncollected_at >= now - N d``,
  inclusive: still flagged AT the window end, not one microsecond later)
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest import mock
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import new_user
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)


def member_date(invoke, case, patch):
    day = case.date
    for text in (day.isoformat(), day.isoformat() + "T23:59:59", day.strftime("%d/%m/%Y"), day.strftime("%d-%m-%Y")):
        assert invoke(text) == day, (case.name, text)
    assert invoke("") is None


def payment_subject(invoke, case, patch):
    end = case.bounds[1]
    space = case.space()
    for due, expected in ((end - EDGE, case.date), (end, (end.astimezone(NY)).date())):
        payment = NS(pk=1, status="pending", amount=Decimal("5"), currency="USD", makerspace=space, due_at=due)
        assert invoke(payment, audience="member").due_date == expected.isoformat(), (case.name, due)
    assert (end.astimezone(NY)).date() == case.date + DAY


def gst_row(invoke, case, patch):
    end = case.bounds[1]
    space = case.space()
    for issued, expected in ((end - EDGE, case.date), (end, case.date + DAY)):
        doc = NS(tax_breakdown={"figures": {"taxable": "1", "gross": "1"}}, number="N-1", issued_at=issued)
        assert invoke(space, "b2b", doc)["date"] == expected, (case.name, issued)


def _uncollected(tenant, value):
    """The member's LIMIT-th uncollected job stored at ``value``; the others sit a day inside the window."""
    from apps.machines.job_policy import NO_SHOW_LIMIT
    from apps.machines.models import MachineServiceRequest, MachineType
    from apps.machines.models_service_requests import ServiceQueue
    tag = uuid4().hex[:8]
    # A request waits in exactly one of a bucket or a queue (CHECK ``service_req_bucket_xor_queue``); a custom type must be owned by its space.
    kind = fill(MachineType, tenant.ctx, makerspace=tenant.space, name="Census " + tag, slug="census-" + tag)
    queue = fill(ServiceQueue, tenant.ctx, makerspace=tenant.space, machine_type=kind, name="Census " + tag)
    member = new_user("r13")
    for _ in range(NO_SHOW_LIMIT - 1):
        fill(MachineServiceRequest, tenant.ctx, makerspace=tenant.space, queue=queue, member=member, status=MachineServiceRequest.Status.UNCOLLECTED,
             uncollected_at=value + DAY)
    return fill(MachineServiceRequest, tenant.ctx, makerspace=tenant.space, queue=queue, member=member, status=MachineServiceRequest.Status.UNCOLLECTED,
                uncollected_at=value)


def _flagged(invoke, tenant, at, row):
    with mock.patch("apps.machines.notifications_job_flow.notify_job", return_value=None) as notify:
        invoke(row)
    return [row.pk] if notify.called else []


def _window():
    from apps.machines.job_policy import NO_SHOW_WINDOW_DAYS
    return NO_SHOW_WINDOW_DAYS * DAY


_B, _N, _G, _J = ("admin_api.bulk_import_members", "payments.notification_projections", "operations.reports_tax_gst",
                  "machines.notifications_job_flow")
CASES = {
    key(_B, "_date"): callable_case(key(_B, "_date"), member_date),
    key(_N, "payment_subject"): callable_case(key(_N, "payment_subject"), payment_subject),
    key(_G, "_row"): callable_case(key(_G, "_row"), gst_row),
    key(_J, "flag_no_shows"): liveness(key(_J, "flag_no_shows"), ((_uncollected, "live_gte", _window),), _flagged, scoped=False, per_probe=True),
}
DATABASE_CASES = {key(_J, "flag_no_shows")}
