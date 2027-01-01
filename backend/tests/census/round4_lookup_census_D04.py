"""Persisted lookup witnesses use the same scalar probe driver as pure helpers.

These prove only the named reader, not the owning order/renewal workflows.
The ORM performs the real date, status and tenant filters; no queryset is mocked.
"""
from datetime import timedelta

from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import EDGE, key


def audit_count(world):
    from apps.audit.models import AuditLog
    return AuditLog.objects.filter(makerspace=world.space).count()


def hold_window(case, patch):
    from apps.shop.models import ShopSettings

    world, foreign = seed_world(case.now), seed_world(case.now)
    ShopSettings.objects.create(makerspace=foreign.space, online_hold_minutes=31, desk_hold_hours=72)
    before = audit_count(world)
    for rail, expected in ((True, timedelta(minutes=15)), (False, timedelta(hours=48))):
        yield Probe({"space": world.space, "rail": rail}, expected)
    assert ShopSettings.objects.filter(makerspace=world.space).count() == 0
    row = ShopSettings.objects.create(makerspace=world.space, online_hold_minutes=5, desk_hold_hours=1)
    for minutes, hours in ((5, 1), (120, 720)):
        row.online_hold_minutes, row.desk_hold_hours = minutes, hours
        row.save(update_fields=["online_hold_minutes", "desk_hold_hours"])
        for rail, expected in ((True, timedelta(minutes=minutes)), (False, timedelta(hours=hours))):
            yield Probe({"space": world.space, "rail": rail}, expected)
        row.refresh_from_db()
        assert (row.online_hold_minutes, row.desk_hold_hours) == (minutes, hours)
    assert ShopSettings.objects.filter(makerspace=world.space).count() == 1
    assert audit_count(world) == before


def summary_schedule(case, patch):
    from apps.operations.models_report_schedules import ReportSchedule

    world, foreign = seed_world(case.now), seed_world(case.now)
    ReportSchedule.objects.create(makerspace=foreign.space, report_key="membership-monthly-summary",
                                  next_run_at=case.bounds[0])
    before = audit_count(world)
    yield Probe({"makerspace": world.space}, None)
    ReportSchedule.objects.create(makerspace=world.space, report_key="other", next_run_at=case.bounds[0])
    first = ReportSchedule.objects.create(makerspace=world.space, report_key="membership-monthly-summary",
                                          next_run_at=case.bounds[1], is_active=False)
    ReportSchedule.objects.create(makerspace=world.space, report_key="membership-monthly-summary",
                                  next_run_at=case.bounds[0], is_active=True)
    # First PK wins even when another row has an earlier next_run_at or is active.
    yield Probe({"makerspace": world.space}, first)
    assert ReportSchedule.objects.filter(makerspace=world.space).count() == 3
    first.refresh_from_db()
    assert (first.next_run_at, first.is_active) == (case.bounds[1], False)
    assert audit_count(world) == before


def previous_term(case, patch):
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    from tests.fixed_roles.helpers import assign_builtin_roles

    world, foreign = seed_world(case.now), seed_world(case.now)
    membership = assign_builtin_roles(world.actor, world.space, "member")
    other = assign_builtin_roles(foreign.actor, foreign.space, "member")
    plan = MembershipPlan.objects.create(makerspace=world.space, name="Census", interval="monthly")
    other_plan = MembershipPlan.objects.create(makerspace=foreign.space, name="Other", interval="monthly")
    start, end = case.bounds
    before = audit_count(world)
    yield Probe({"membership": membership, "before": start}, None)
    base = {"membership": membership, "plan": plan, "ends_at": end}
    MembershipTerm.objects.create(**base, starts_at=start - timedelta(days=2))
    tied = MembershipTerm.objects.create(**base, starts_at=start - timedelta(days=1))
    newest = MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=start,
                                           ends_at=end + timedelta(days=1))
    MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=start - timedelta(days=3),
                                  ends_at=end + timedelta(days=2), status="cancelled")
    MembershipTerm.objects.create(membership=other, plan=other_plan, starts_at=start - timedelta(days=4),
                                  ends_at=end + timedelta(days=3))
    for at, expected in ((start - EDGE, tied), (start, tied), (start + EDGE, newest)):
        yield Probe({"membership": membership, "before": at}, expected)
    yield Probe({"membership": membership}, newest)
    assert MembershipTerm.objects.filter(membership=membership).count() == 4
    assert audit_count(world) == before


def pickup_choice(case, patch):
    from apps.events.models import Event
    from apps.shop import checkout

    world, foreign = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    event = Event.objects.create(makerspace=world.space, title="Pickup", status="published", is_public=True,
        starts_at=start, ends_at=end, timezone_name="America/New_York", registration_audience="accounts")
    other = Event.objects.create(makerspace=foreign.space, title="Other", status="published", is_public=True,
        starts_at=start, ends_at=end + timedelta(days=1), timezone_name="America/New_York",
        registration_audience="accounts")
    before = audit_count(world)
    yield Probe({"space": world.space, "data": {}}, ("space", None))
    data = {"pickup_at": "event", "pickup_event_id": event.pk}
    for at, allowed in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        patch.setattr(checkout.timezone, "now", lambda: at)
        if allowed:
            yield Probe({"space": world.space, "data": data}, ("event", event))
        else:
            # APIException.get_codes assumes ErrorDetail leaves. ShopRefused
            # deliberately exposes a raw detail dict; use the explicit code.
            yield from refused_pickup(world, data)
    patch.setattr(checkout.timezone, "now", lambda: start)
    yield from refused_pickup(world, {**data, "pickup_event_id": other.pk})
    event.status = "draft"
    event.save(update_fields=["status"])
    yield from refused_pickup(world, data)
    assert Event.objects.filter(makerspace=world.space).count() == 1
    assert audit_count(world) == before


def refused_pickup(world, data):
    from apps.shop.errors import ShopRefused
    yield Probe({"space": world.space, "data": data}, error=ShopRefused, status=400,
                codes="pickup_event_invalid", attributes={"code": "pickup_event_invalid"})


CASES = {operation: point_adapter(operation, witnesses) for operation, witnesses in (
    (key("shop.checkout", "_window"), hold_window),
    (key("makerspaces.membership_summary", "schedule_for"), summary_schedule),
    (key("makerspaces.membership_plan_types", "previous_term"), previous_term),
    (key("shop.checkout", "pickup_choice"), pickup_choice),
)}
DATABASE_CASES = set(CASES)
