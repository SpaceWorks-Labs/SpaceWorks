"""Family proofs, round 7 (wave 630): local-day windows, rolling windows, future-skew validators, cooldowns.

Space-local day and space timezone per decision 627: the scenario clock ``case.now`` is 23:30 on
the scenario's New York day, ``case.bounds`` are that day's UTC midnight-to-midnight (23, 24 or
25 hours on the two DST days). Expected values are literals built from those bounds; the day
before and the day after a scenario day are never DST days, so +/- 24 hours is exact there.
"""
from datetime import time, timedelta
from types import SimpleNamespace as NS

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_boundaries import edge_probes
from tests.census.adapters.d04_points import Probe
from tests.census.adapters.d04_refusals import Refusal, mixed_adapter
from tests.census.scenarios_census_D04 import EDGE, key, instant

T, F = True, False
DAY = timedelta(days=1)
# Month rollover contract: the first of the next month keeps the time of day (UTC instants here).
NEXT_MONTH_START = {"spring": "2024-04-01T05:00Z", "fall": "2024-12-01T04:00Z", "month_end": "2024-02-01T05:00Z",
                    "leap_end": "2024-03-01T05:00Z", "year_end": "2025-01-01T05:00Z"}


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def local_parse_window(case, patch):
    space, (start, end) = case.space(), case.bounds
    day = case.date
    iso = day.isoformat()
    base = {"space": space}
    yield Probe({**base, "start": iso, "end": iso, "now": case.now}, (day, day, start, end))
    yield Probe({**base, "start": "garbage", "end": iso, "now": start}, (day, day, start, end))
    yield Probe({**base, "start": None, "end": iso, "now": start - EDGE},
                (day - DAY, day, start - DAY, end))
    yield Probe({**base, "start": None, "end": iso, "now": start}, (day, day, start, end))
    yield Probe({**base, "start": None, "end": iso, "now": end - EDGE}, (day, day, start, end))
    yield Probe({**base, "start": None, "end": iso, "now": end}, (day + DAY, day + DAY, end, end + DAY))


def guest_day_window(case, patch):
    from apps.makerspaces.guest_pass_policy import GuestPassError

    space, (start, end) = case.space(), case.bounds
    values = {"makerspace": space, "day": case.date}
    yield Probe({**values, "now": start - EDGE}, (start, end, case.date))
    yield Probe({**values, "now": start}, (start, end, case.date))
    yield Probe({**values, "now": start + EDGE}, (start + EDGE, end, case.date))
    yield Probe({**values, "now": end - EDGE}, (end - EDGE, end, case.date))
    yield Refusal({**values, "now": end}, error=GuestPassError, code="pass_day_in_past",
                  read=lambda error: error.error_code)


def guest_event_window(case, patch):
    start, end = case.bounds
    yield Probe({"starts_at": start, "ends_at": end}, (start - timedelta(hours=1), end))
    yield Probe({"starts_at": start, "ends_at": end, "return_hours": None}, (start - timedelta(hours=1), end))
    yield Probe({"starts_at": start, "ends_at": end, "return_hours": 48},
                (start - timedelta(hours=1), end + timedelta(hours=48)))  # absolute hours, not wall clock


def month_next_period(case, patch):
    start = case.bounds[0]
    yield Probe({"at": start, "grain": "month"}, instant(NEXT_MONTH_START[case.name]))
    yield Probe({"at": start, "grain": "week"}, start + timedelta(days=7))
    yield Probe({"at": start, "grain": "day"}, start + DAY)  # an absolute 24 hours even on a DST day


def website_window(case, patch):
    from apps.events import website_projection

    start, end = case.bounds
    yield Probe({"target": NS(starts_at=start, ends_at=end)}, (start, end))

    def series(at, minutes):
        return website_projection.EventSeries(
            recurrence_timezone="America/New_York", dtstart_local_date=case.date, dtstart_local_time=at,
            duration_minutes=minutes)

    yield Probe({"target": series(time(0, 0), 60)}, (start, start + timedelta(hours=1)))
    yield Probe({"target": series(time(23, 30), 30)}, (case.now, case.now + timedelta(minutes=30)))
    yield Probe({"target": series(time(0, 0), 1440)}, (start, start + DAY))  # duration is absolute minutes


def maintenance_due(case, patch):
    day = case.date

    def schedule(**values):
        return NS(**{"is_active": True, "trigger": "days", "next_due": day, **values})

    for today, expected in ((day - DAY, F), (day, T), (day + DAY, T)):
        yield Probe({"schedule": schedule(), "today": today}, expected)
    yield Probe({"schedule": schedule(is_active=False), "today": day + DAY}, False)


def domain_cooldown(case, patch):
    from apps.makerspaces import domain_verification_checks as checks

    changed = case.bounds[0]
    space = NS(frontend_domain="a.example.test", frontend_domain_changed_at=changed)
    patch.setattr(settings, "DOMAIN_CHANGE_COOLDOWN_SECONDS", 3600)

    def bind(at):
        freeze(patch, at)
        return {"makerspace": space, "normalized_domain": "b.example.test"}

    yield from edge_probes(changed + timedelta(seconds=3600), (Probe(expected=T), Probe(expected=F), Probe(expected=F)), bind)
    freeze(patch, changed + EDGE)
    yield Probe({"makerspace": space, "normalized_domain": "a.example.test"}, False)
    yield Probe({"makerspace": NS(frontend_domain="a.example.test", frontend_domain_changed_at=None),
                 "normalized_domain": "b.example.test"}, False)
    patch.setattr(checks.settings, "DOMAIN_CHANGE_COOLDOWN_SECONDS", 0)
    yield Probe({"makerspace": space, "normalized_domain": "b.example.test"}, False)


def future_skew():
    """Future dating is refused strictly beyond five minutes of clock skew, tolerated up to it."""
    def witnesses(case, patch):
        now = case.now
        freeze(patch, now)
        edge = now + timedelta(minutes=5)
        yield Probe({"self": None, "value": now - DAY}, now - DAY)
        yield Probe({"self": None, "value": edge}, edge)
        yield Probe({"self": None, "value": edge + EDGE}, error=ValidationError, status=400, codes=["invalid"])
    return witnesses


def snooze_until(case, patch):
    now = case.now
    freeze(patch, now)
    limit = now + timedelta(days=30)
    refuse = {"error": ValidationError, "status": 400, "codes": ["invalid"]}
    yield Probe({"self": None, "value": now}, **refuse)
    yield Probe({"self": None, "value": now + EDGE}, now + EDGE)
    yield Probe({"self": None, "value": limit}, limit)
    yield Probe({"self": None, "value": limit + EDGE}, **refuse)


def report_window_ab(case, patch):
    now, start = case.now, case.bounds[0]
    freeze(patch, now)
    for end, expected in ((now + EDGE, now), (now, now), (now - EDGE, now - EDGE)):
        yield Probe({"date_range": (start, end)}, (start, expected))
    yield Probe({"date_range": None}, (None, now))
    yield Probe({"date_range": (start, None)}, (start, now))


def report_window_machine(case, patch):
    now, start = case.now, case.bounds[0]
    freeze(patch, now)
    created = start
    yield Probe({"date_range": (start - DAY, now + EDGE), "created_at": created}, (created, now))
    yield Probe({"date_range": (start - DAY, now - EDGE), "created_at": created}, (created, now - EDGE))
    yield Probe({"date_range": (start + timedelta(hours=1), None), "created_at": created},
                (start + timedelta(hours=1), now))
    yield Probe({"date_range": None, "created_at": created}, (created, now))


def report_window_sessions(case, patch):
    now, start = case.now, case.bounds[0]
    yield Probe({"date_range": None, "now": now}, (now - timedelta(days=30), now))  # 30 absolute days
    for end, expected in ((now + EDGE, now), (now, now), (now - EDGE, now - EDGE)):
        yield Probe({"date_range": (start, end), "now": now}, (start, expected))
    yield Probe({"date_range": (None, now - EDGE), "now": now},
                (now - EDGE - timedelta(days=30), now - EDGE))


def report_window_r2(case, patch):
    now, start = case.now, case.bounds[0]
    yield Probe({"date_range": None, "space": None, "now": now}, (now - timedelta(days=30), now))
    yield Probe({"date_range": (start, now), "space": None, "now": now + DAY}, (start, now))
    yield Probe({"date_range": (None, now), "space": None, "now": now + DAY}, (now - timedelta(days=30), now))
    yield Probe({"date_range": (start, None), "space": None, "now": now}, (start, now))


def abandoned_minimum_age(case, patch):
    from apps.evidence.abandoned_upload_candidates import InvalidAbandonedPolicy

    for ttl, days, seconds in ((300, 1, 86400), (86399, 1, 86400), (86400, 1, 86401), (86401, 1, 86402),
                               (300, 2, 172800), (300, 3650, 3650 * 86400)):
        patch.setattr(settings, "EVIDENCE_URL_TTL_SECONDS", ttl)
        yield Probe({"effective_days": days}, timedelta(seconds=seconds))
    for days in (0, 3651, -1):
        yield Probe({"effective_days": days}, error=InvalidAbandonedPolicy)


def webhook_previous(case, patch):
    until = case.bounds[1]

    def destination(**values):
        return NS(**{"previous_secret_valid_until": until, "previous_signing_secret": "enc",
                     "get_previous_signing_secret": lambda: "old-secret", **values})

    yield from edge_probes(until, (Probe(expected="old-secret"), Probe(expected=""), Probe(expected="")),
                           lambda at: {"destination": destination(), "now": at})
    yield Probe({"destination": destination(previous_signing_secret=""), "now": until - DAY}, "")
    yield Probe({"destination": destination(previous_secret_valid_until=None), "now": until - DAY}, "")


CASES = {key(module, name): mixed_adapter(key(module, name), witnesses) for module, name, witnesses in (
    ("operations.schedule", "parse_window", local_parse_window),
    ("makerspaces.guest_pass_issue", "day_window", guest_day_window),
    ("makerspaces.guest_pass_issue", "event_window", guest_event_window),
    ("operations.reports_de_common", "next_period", month_next_period),
    ("events.website_projection", "window", website_window),
    ("maintenance.meters", "due", maintenance_due),
    ("makerspaces.domain_verification_checks", "domain_change_cooldown_active", domain_cooldown),
    ("payments.serializers_reconciliation", "ManualSettlementSerializer.validate_received_at", future_skew()),
    ("payments.serializers_collection_sheet", "CollectionRowSerializer.validate_received_at", future_skew()),
    ("payments.serializers_refunds_offline", "ManualRefundReceiptSerializer.validate_refunded_at", future_skew()),
    ("notifications.views_inbox_snooze", "InboxSnoozeSerializer.validate_until", snooze_until),
    ("operations.reports_ab_common", "window", report_window_ab),
    ("operations.reports_machine_common", "window", report_window_machine),
    ("operations.reports_machine_sessions", "window", report_window_sessions),
    ("operations.reports_r2_common", "window", report_window_r2),
    ("evidence.abandoned_upload_candidates", "minimum_age", abandoned_minimum_age),
    ("integrations.webhook_secrets", "live_previous_secret", webhook_previous),
)}
