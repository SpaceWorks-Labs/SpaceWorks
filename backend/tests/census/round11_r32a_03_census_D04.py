"""Round 32A shard 03 (decisions 627, 760, 1016): stored-instant ``liveness`` rows and the report-schedule / provenance clock hand-offs.

* ``ledger_query_querysets._annotated_item_queryset``       ``overdue`` is ``due < now`` STRICT (a reviewed loan: ``request.return_due_at``)
* ``ledger_query_querysets._annotated_container_queryset``  the same strict ``due_at < now`` for a container-only direct loan
* ``reminder_members.unfinished_subjects``                  a subject is discovered once ``starts_at <= now - offset`` (inclusive)
* ``consumable_shortages.planned_shortages``                an activity is listed while ``ends_at >= now`` and ``starts_at <= now + 30 days`` (both inclusive)
* ``report_exports_provenance.build_provenance``            ``generated_at`` is the explicit ``now``, else the clock
* ``report_schedule_services.run_schedule``                 the claim instant (explicit ``now`` or the clock) is shared by claim and build
* ``report_schedule_services.schedule_inputs``              a rolling window is exactly ``now - N elapsed days``; calendar dates keep their labels (machine reports: tenant-local midnights)
* ``report_schedule_services._build_and_deliver``           the delivery link expires ``now + REPORT_DELIVERY_URL_TTL_SECONDS`` (elapsed seconds); a failed build has no expiry
* ``cloud_jobs.diagnostics.installer_roundtrip``            the nonce lives 60 elapsed seconds in the cache and is refused unless 32 hex digits
"""
from datetime import datetime, time, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make, mk_world, tenants
from tests.census.round11_r8_world_census_D04 import ZERO, loan
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
NY = ZoneInfo("America/New_York")


def _item(tenant, value):
    from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
    from tests.return_helpers import make_issued_request, make_product
    request = make_issued_request(tenant.space, tenant.actor, [(make_product(tenant.space), 1)])
    HardwareRequest.objects.filter(pk=request.pk).update(return_due_at=value)
    return HardwareRequestItem.objects.get(request=request)


def _overdue_items(invoke, tenant, at, row):
    return [found["ledger_item_id"] for found in invoke(tenant.space.pk).filter(overdue=True).values("ledger_item_id")]


def _container_loan(tenant, value):
    from apps.hardware_requests.self_checkout_models import PublicToolLoan
    from tests.return_helpers import make_box
    request = loan(tenant, value)
    return PublicToolLoan.objects.create(
        makerspace=tenant.space, request=request, requester=tenant.member, container=make_box(tenant.space), target_type="direct",
        target_id=request.pk, target_label="Tool", source=PublicToolLoan.Source.ADMIN_DIRECT, due_at=value)


def _overdue_loans(invoke, tenant, at, row):
    return [found["loan_id"] for found in invoke(tenant.space.pk).filter(overdue=True).values("loan_id")]


_EVENT = make("apps.events.models.Event", "starts_at", title="r32a", ends_at=lambda tenant, value: value + HOUR, is_public=True,
              status="published")


def _unfinished(invoke, tenant, at, row):
    from apps.events.models import Event
    return invoke(Event.objects.filter(makerspace=tenant.space), tenant.space, "event", [3600], now=at)


def shortages(invoke, case, patch):
    """The seeded workshop event and room booking (``setup_activity``) are moved to the probe edges; the roll-up lists them while
    ``ends_at >= now`` (inclusive) and ``starts_at <= now + 30 days`` (inclusive)."""
    from apps.events.models import Event
    from apps.bookings.models import Booking
    from tests.operations.test_consumable_context_reports import setup_activity
    space, actor, product, event, booking = setup_activity("r32a-" + uuid4().hex[:8])
    end = case.bounds[1]

    def listed():
        return {row["subject_kind"] for row in invoke(actor, space)}

    def place(starts, ends):
        Event.objects.filter(pk=event.pk).update(starts_at=starts, ends_at=ends)
        Booking.objects.filter(pk=booking.pk).update(starts_at=starts, ends_at=ends)
    place(end - HOUR, end)  # ends exactly at the edge
    for at, present in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        freeze(patch, at)
        assert listed() == ({"event", "booking"} if present else set()), (case.name, "ends_at", at)
    place(end + 30 * DAY, end + 30 * DAY + HOUR)  # starts exactly 30 days after the edge
    for at, present in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        freeze(patch, at)
        assert listed() == ({"event", "booking"} if present else set()), (case.name, "starts_at", at)


def provenance(invoke, case, patch):
    from django.utils import timezone
    clock = case.now + HOUR
    patch.setattr(timezone, "now", lambda: clock)
    explicit = invoke("census", version=3, makerspace_id=1, generated_by="schedule:1", now=case.now)
    fallback = invoke("census", version="3", makerspace_id=1, generated_by="schedule:1", filters={"a": 1})
    assert explicit.generated_at == case.now and fallback.generated_at == clock, case.name
    assert (fallback.report_version, fallback.filters) == (3, {"a": 1}), case.name


def _schedule(tenant, **given):
    from apps.operations.models_report_schedules import ReportSchedule
    from tests.census.round11_mk_world_census_D04 import fill
    return fill(ReportSchedule, tenant.ctx, makerspace=tenant.space, report_key="r32a", next_run_at=given.pop("next_run_at"), **given)


def run_schedule(invoke, case, patch):
    from django.utils import timezone
    from apps.operations import report_schedule_services as services
    own, _ = tenants(mk_world(case))
    seen = []
    row = _schedule(own, next_run_at=case.now)
    patch.setattr(services, "_claim", lambda schedule_id, now, force, counts, *, actor, checked_report: seen.append(("claim", now, force, actor)) or row)
    patch.setattr(services, "_skip_reason", lambda schedule, definition: "")
    patch.setattr(services, "_build_and_deliver", lambda schedule, definition, now, actor: seen.append(("build", now, actor)))
    counts = {"delivered": 0, "failed": 0, "skipped": 0}
    assert invoke(row.pk, now=case.now, counts=counts, force=True, actor=own.actor) is None
    assert seen == [("claim", case.now, True, own.actor), ("build", case.now, own.actor)], (case.name, seen)
    assert counts == {"delivered": 0, "failed": 0, "skipped": 1}
    seen.clear()
    clock = case.now + HOUR
    patch.setattr(timezone, "now", lambda: clock)
    invoke(row.pk)
    assert seen == [("claim", clock, False, None), ("build", clock, None)], (case.name, seen)
    patch.setattr(services, "_claim", lambda schedule_id, now, force, counts, *, actor, checked_report: None)
    seen.clear()
    assert invoke(row.pk, now=case.now) is None and seen == []


def schedule_inputs(invoke, case, patch):
    from apps.operations.report_date_ranges import CalendarDateRange
    from apps.operations.report_definitions_machines import MACHINE_REPORT_KEYS
    space = NS(timezone="America/New_York")
    rolling = NS(filters={"window_days": 7}, report_key="r32a", makerspace=space)
    window, filters = invoke(rolling, case.now)
    assert window == (case.now - 7 * DAY, case.now) and filters == {}, (case.name, window)  # 7 ELAPSED days, whatever the local calendar did
    day = case.date.isoformat()
    calendar = NS(filters={"start": day, "end": day}, report_key="r32a", makerspace=space)
    window, _ = invoke(calendar, case.now)
    assert isinstance(window, CalendarDateRange) and window.labels == (case.date, case.date + DAY), (case.name, window)
    machine = NS(filters={"start": day, "end": day}, report_key=sorted(MACHINE_REPORT_KEYS)[0], makerspace=space)
    window, _ = invoke(machine, case.now)
    start, end = (datetime.combine(case.date + offset, time.min, tzinfo=NY) for offset in (timedelta(0), DAY))
    assert tuple(window) == (start, end) and window.labels == (case.date, case.date + DAY), (case.name, tuple(window))
    assert invoke(NS(filters={}, report_key="r32a", makerspace=space), case.now)[0] is None


def build_and_deliver(invoke, case, patch):
    from django.conf import settings
    from apps.operations import notifications_p2_reports, report_schedule_services as services
    from apps.operations import reports
    from apps.operations.cloud_jobs import admission
    own, _ = tenants(mk_world(case))
    row = _schedule(own, next_run_at=case.now, created_by=own.actor)
    from apps.accounts import rbac
    definition = NS(key="r32a", version=1, required_action=rbac.Action.MANAGE_MAKERSPACE)
    patch.setattr(settings, "REPORT_DELIVERY_URL_TTL_SECONDS", 900, raising=False)
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full", raising=False)
    patch.setattr(admission, "assert_report", lambda schedule: None)
    patch.setattr(reports, "report_rows", lambda *args, **kwargs: [{"a": 1}])
    patch.setattr(services, "validate_condition", lambda condition, definition: {})
    patch.setattr(services, "condition_matches", lambda condition, rows: True)
    patch.setattr(services, "csv_bytes", lambda rows, provenance=None: b"a\n1\n")
    patch.setattr(services, "report_object_key", lambda *args: "reports/census/key.csv")
    patch.setattr(services, "store_report_object", lambda *args: None)
    signed = []

    def sign(object_key, report_date):
        signed.append((object_key, report_date))
        return "https://example.test/signed"

    patch.setattr(services, "signed_download_url", sign)
    patch.setattr(services, "_send", lambda *args, **kwargs: [])
    patch.setattr(notifications_p2_reports, "notify_report", lambda delivery: None)
    sent = invoke(row, definition, case.now, own.actor)
    assert (sent.status, sent.expires_at) == ("sent", case.now + timedelta(seconds=900)), (case.name, sent.status, sent.error)
    assert signed == [(sent.object_key, case.now.date())]

    def fail_sign(object_key, report_date):
        raise RuntimeError("storage")

    patch.setattr(services, "signed_download_url", fail_sign)
    failed = invoke(row, definition, case.now, own.actor)
    assert (failed.status, failed.expires_at) == ("failed", case.now + timedelta(seconds=900)), (case.name, failed.status)  # the object was already stored
    patch.setattr(services, "csv_bytes", lambda rows, provenance=None: (_ for _ in ()).throw(RuntimeError("render")))
    broken = invoke(row, definition, case.now, own.actor)
    assert (broken.status, broken.object_key, broken.expires_at) == ("failed", "", None), (case.name, broken.status)


def installer_roundtrip(invoke, case, patch):
    from apps.operations.cloud_jobs import diagnostics
    stored = {}
    patch.setattr(diagnostics, "cache", NS(set=lambda name, value, timeout=None: stored.update({name: (value, timeout)})))
    nonce = uuid4().hex
    invoke(nonce)
    assert stored == {"spaceworks:installer:roundtrip:" + nonce: (nonce, 60)}, case.name
    for bad in ("", nonce[:-1], nonce.upper(), nonce + "0", None, 7):
        with pytest.raises(ValueError):
            invoke(bad)
    assert len(stored) == 1


_ITEM, _CONTAINER = (key("operations.ledger_query_querysets", name) for name in ("_annotated_item_queryset", "_annotated_container_queryset"))
_UNFINISHED = key("operations.reminder_members", "unfinished_subjects")
_SHORT = key("operations.consumable_shortages", "planned_shortages")
_PROVENANCE = key("operations.report_exports_provenance", "build_provenance")
_S = "operations.report_schedule_services"
_RUN, _INPUTS, _BUILD = (key(_S, name) for name in ("run_schedule", "schedule_inputs", "_build_and_deliver"))
_ROUNDTRIP = key("operations.cloud_jobs.diagnostics", "installer_roundtrip")
CASES = {
    _ITEM: liveness(_ITEM, ((_item, "due_lt", ZERO),), _overdue_items),
    _CONTAINER: liveness(_CONTAINER, ((_container_loan, "due_lt", ZERO),), _overdue_loans),
    _UNFINISHED: liveness(_UNFINISHED, ((_EVENT, "due_lte", HOUR),), _unfinished),
    _SHORT: callable_case(_SHORT, shortages),
    _PROVENANCE: callable_case(_PROVENANCE, provenance),
    _RUN: callable_case(_RUN, run_schedule),
    _INPUTS: callable_case(_INPUTS, schedule_inputs),
    _BUILD: callable_case(_BUILD, build_and_deliver),
    _ROUNDTRIP: callable_case(_ROUNDTRIP, installer_roundtrip),
}
# setup_activity writes mandatory-encrypted rows: prepare_tenant_key refuses an atomic block, so it needs autocommit
TRANSACTIONAL_CASES = {_SHORT}
DATABASE_CASES = set(CASES) - {_PROVENANCE, _INPUTS, _SHORT}
