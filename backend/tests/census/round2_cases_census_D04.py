"""Reviewed code contracts for round-two census adapters (decisions 575/576)."""
from datetime import timedelta

from tests.census.adapters.d04_windows import window_adapter
from tests.census.scenarios_census_D04 import key


def email_quota_marker(case, patch):
    """The UTC month marker must match managed_hosting.enforcement._month_start."""
    from apps.integrations import dispatch_outbox as module
    from apps.integrations.models import EmailLog
    from tests.census.adapters.d04_world import seed_world

    world = seed_world(case.now)
    patch.setattr(module.timezone, "now", lambda: case.now)
    # Literal UTC months intentionally differ from the tenant month at local 23:30.
    expected = {"spring": "2024-03-01", "fall": "2024-11-01", "month_end": "2024-02-01",
                "leap_end": "2024-03-01", "year_end": "2025-01-01"}[case.name]
    values = dict(makerspace=world.space, to_email=world.actor.email, subject="Census marker",
                  text_body="", source_kind="events.ticket_claim", source_metadata={"keep": "value"})
    row = module._create_email_log(**values)
    row.refresh_from_db()
    assert row.source_metadata == {"keep": "value", "quota_admission": "reserved", "quota_month": expected}
    assert row.status == EmailLog.Status.PENDING
    assert EmailLog.objects.filter(makerspace=world.space).count() == 1
    original = row.pk
    # Resuming an old held intent updates that row, including the admission month.
    row.status = EmailLog.Status.FAILED
    row.source_metadata = {"quota_admission": "held"}
    row.save(update_fields=["status", "source_metadata"])
    EmailLog.objects.filter(pk=row.pk).update(created_at=case.now - timedelta(days=40))
    for _ in range(2):
        admitted = module._create_email_log(held_intent=row, **values)
        admitted.refresh_from_db()
        assert (admitted.pk, admitted.status, admitted.source_metadata) == (
            original, EmailLog.Status.PENDING,
            {"keep": "value", "quota_admission": "reserved", "quota_month": expected})
        assert EmailLog.objects.filter(makerspace=world.space).count() == 1


def tenant_day_candidates(case, patch):
    """Discovery groups real eligible tenants once per instant and shares one row budget."""
    from django.utils import timezone as clock
    from apps.makerspaces import scheduled_scope
    from apps.makerspaces.models import Makerspace
    from apps.payments.donations import tasks as module
    from tests.modules.switch_matrix_helpers import LIVE_FEATURES, MODULE_KEYS, live_space

    sources = ("finance.recurring_donations", "finance.sponsors")
    tenants = [live_space("d04-discovery-" + str(index), MODULE_KEYS) for index in range(4)]
    for tenant, zone in zip(tenants, ("America/New_York", "America/New_York", "Asia/Tokyo", "UTC")):
        tenant.timezone = zone
        tenant.save(update_fields=["timezone"])
    disabled = tenants[-1]
    disabled.enabled_features = sorted(set(LIVE_FEATURES) - set(sources))
    disabled.save(update_fields=["enabled_features"])
    fixture_ids = [tenant.pk for tenant in tenants]
    real_live = scheduled_scope.live_space_ids
    patch.setattr(scheduled_scope, "live_space_ids", lambda source, *_rest: real_live(
        source, queryset=Makerspace.objects.filter(pk__in=fixture_ids)))
    calls, ticks = [], []
    patch.setattr(module.timezone, "now", lambda: ticks.append(True) or current)

    def finder(limit, today, *, makerspace_ids):
        calls.append((limit, today, list(makerspace_ids)))
        return makerspace_ids[:limit]

    day, edge = case.date, timedelta(microseconds=1)
    start, end = case.bounds
    moments = ((start - edge, day - timedelta(days=1), day), (start, day, day),
               (case.now, day, day + timedelta(days=1)), (end - edge, day, day + timedelta(days=1)),
               (end, day + timedelta(days=1), day + timedelta(days=1)))
    with clock.override("UTC"):
        for source in sources:
            for current, west_day, east_day in moments:
                groups = [(west_day, fixture_ids[:2]), (east_day, fixture_ids[2:3])]
                if west_day == east_day:
                    groups = [(west_day, fixture_ids[:3])]
                for budget in (0, 1, 2, 3, 4):
                    calls.clear()
                    ticks.clear()
                    expected, expected_calls = [], []
                    for today, ids in groups:
                        remaining = budget - len(expected)
                        if remaining <= 0:
                            break
                        expected_calls.append((remaining, today, ids))
                        expected.extend((pk, today) for pk in ids[:remaining])
                    assert module._local_candidates(source, finder, budget) == expected
                    assert calls == expected_calls
                    assert ticks == [True]
            # Switching discovery off retains the tenant, and switching on restores it.
            current = case.now
            calls.clear()
            assert disabled.pk not in {pk for pk, _ in module._local_candidates(source, finder, 10)}
            disabled.enabled_features = sorted(LIVE_FEATURES)
            disabled.save(update_fields=["enabled_features"])
            calls.clear()
            assert module._local_candidates(source, finder, 10) == [
                (tenants[0].pk, day), (tenants[1].pk, day),
                (tenants[2].pk, day + timedelta(days=1)), (disabled.pk, day + timedelta(days=1))]
            assert Makerspace.objects.filter(pk__in=fixture_ids).count() == 4
            disabled.enabled_features = sorted(set(LIVE_FEATURES) - set(sources))
            disabled.save(update_fields=["enabled_features"])


# The literal 409/code contracts are defined in contributions/errors.py and
# hackathons/admission_errors.py; the predicates are [opens, closes), and an
# application must additionally precede event.ends_at. These are helper proofs,
# not proofs of their transaction-owning callers.
CASES = {
    key("events.contributions.role_workflow", "_open"): window_adapter(
        key("events.contributions.role_workflow", "_open"),
        opens=("posting", "opens_at"), closes=("posting", "closes_at"),
        constants={("posting", "state"): "open"}, error=(409, "posting_closed"), clock=True),
    key("events.hackathons.admission_workflow", "require_application_open"): window_adapter(
        key("events.hackathons.admission_workflow", "require_application_open"),
        opens=("config", "application_opens_at"), closes=("config", "application_closes_at"),
        constants={("event", "status"): "published"}, terminal=("event", "ends_at"),
        error=(409, "applications_closed")),
    key("integrations.dispatch_outbox", "_create_email_log"): email_quota_marker,
    key("payments.donations.tasks", "_local_candidates"): tenant_day_candidates,
}
DATABASE_CASES = {key("integrations.dispatch_outbox", "_create_email_log"),
                  key("payments.donations.tasks", "_local_candidates")}
