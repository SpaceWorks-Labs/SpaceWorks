"""Round 11 lane ``r5`` shard 01 (decision 760): calendar-free-input witnesses built from plain objects.

Shape: the function reads a stored instant / date and a clock, and turns it into a LOCAL day, a deployment day, an
absolute duration or a liveness verdict. No model is needed, so the witness hands the real function a
``SimpleNamespace`` and freezes ``timezone.now``. Every oracle is built from ``zoneinfo`` literals (``local_midnight``)
or UTC instants, never from the function under test:

* local-day bucket of a stored instant (``get_due_date`` x2, ``local_date``, ``_local_day_bounds_for``,
  ``display_range``, ``_day_end``, ``_buckets``);
* deployment-zone day compared with a stored date (``get_overdue``, decision 681);
* absolute durations that must NOT follow the local calendar (``get_retained_until``, ``invite_expiry``,
  ``reminder_offsets``, ``windows``);
* instant liveness / standing (``get_display_status``, ``standing``, ``_standing``, ``watch._live``).
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from django.test import override_settings
from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_op_world_census_D04 import HOUR, ONE_DAY, local_midnight
from tests.census.scenarios_census_D04 import EDGE, key


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def handover_day_end(case, invoke, patch):
    """``_day_end``: "due today" ends at the SPACE's next local midnight (decision 627), not at UTC midnight."""
    start, end = case.bounds
    space = case.space()
    for at, want in ((start, end), (end - EDGE, end), (end, local_midnight(case.date + 2 * ONE_DAY))):
        assert invoke(space, at) == want, at


def channel_period(case, invoke, patch):
    """``_period``: a report day is labelled by its calendar date, week by the Monday, month by the 1st."""
    day = case.date
    assert invoke(day, "day") == day.isoformat()
    assert invoke(day, "week") == (day - timedelta(days=day.weekday())).isoformat()
    assert invoke(day, "month") == day.replace(day=1).isoformat()
    try:
        invoke(day, "year")
    except ValueError:
        return
    raise AssertionError("an unsupported grain was accepted")


def invoice_overdue(case, invoke, patch):
    """``get_overdue``: an open invoice is overdue once the DEPLOYMENT zone's day passes ``due_on`` (decision 681)."""
    from apps.managed_hosting.models import HostingInvoice

    start, end = case.bounds
    open_row = NS(status=HostingInvoice.Status.OPEN, due_on=case.date)
    paid_row = NS(status="paid", due_on=case.date - ONE_DAY)
    with override_settings(TIME_ZONE="America/New_York"):
        for at, overdue in ((start - EDGE, False), (start, False), (end - EDGE, False), (end, True)):
            freeze(patch, at)
            assert invoke(None, open_row) is overdue, at
            assert invoke(None, paid_row) is False, at


def payment_due_date(case, invoke, patch):
    """``get_due_date``: a stored due instant is shown as the space's LOCAL calendar day (the day-edge instants)."""
    start, end = case.bounds
    space = case.space()
    for at, day in ((start - EDGE, case.date - ONE_DAY), (start, case.date), (end - EDGE, case.date),
                    (end, case.date + ONE_DAY)):
        assert invoke(None, NS(makerspace=space, due_at=at)) == day.isoformat(), at
    assert invoke(None, NS(makerspace=space, due_at=None)) is None


def document_local_date(case, invoke, patch):
    """``local_date``: a document prints its dates in the ISSUER's zone, from an instant or an ISO string."""
    start, end = case.bounds
    document = NS(issuer={"timezone": "America/New_York"})
    for at, day in ((start - EDGE, case.date - ONE_DAY), (start, case.date), (end - EDGE, case.date),
                    (end, case.date + ONE_DAY)):
        assert invoke(document, at) == day.isoformat(), at
        assert invoke(document, at.isoformat()) == day.isoformat(), at
    assert invoke(document, None) == "-"
    assert invoke(NS(issuer={"timezone": "Not/AZone"}), end - EDGE) == (end - EDGE).date().isoformat()  # UTC fallback


def invitation_status(case, invoke, patch):
    """``get_display_status``: an unanswered invitation reads ``expired`` AT its expiry instant, not before."""
    from apps.hosting_requests.serializers import EXPIRING

    end = case.bounds[1]
    row = NS(status=EXPIRING[0], invite_expires_at=end)
    for at, shown in ((end - EDGE, EXPIRING[0]), (end, "expired"), (end + EDGE, "expired")):
        freeze(patch, at)
        assert invoke(None, row) == shown, at
    freeze(patch, end + EDGE)
    assert invoke(None, NS(status="accepted", invite_expires_at=end)) == "accepted"
    assert invoke(None, NS(status=EXPIRING[0], invite_expires_at=None)) == EXPIRING[0]


def replay_retained_until(case, invoke, patch):
    """``get_retained_until``: retention is an ELAPSED duration, so a DST day adds 24 real hours, not a local day."""
    start = case.bounds[0]
    with override_settings(KIOSK_REPLAY_RETENTION_SECONDS=24 * 3600):
        assert invoke(None, NS(completed_at=start)) == (start + 24 * HOUR).isoformat()
    with override_settings(KIOSK_REPLAY_RETENTION_SECONDS=7 * 24 * 3600):
        assert invoke(None, NS(completed_at=start)) == (start + 168 * HOUR).isoformat()


def local_day_of_now(case, invoke, patch):
    """``_local_day_bounds_for``: the half-open UTC bounds of the space's CURRENT local day, clock at the day edges."""
    start, end = case.bounds
    space = case.space()
    previous, following = local_midnight(case.date - ONE_DAY), local_midnight(case.date + 2 * ONE_DAY)
    for at, want in ((start - EDGE, (previous, start)), (start, (start, end)), (end - EDGE, (start, end)),
                     (end, (end, following))):
        freeze(patch, at)
        assert tuple(invoke(space)) == want, at


def invite_expiry(case, invoke, patch):
    """``invite_expiry``: a resource-grant invitation lives seven ELAPSED days from now (168 h, DST-invariant)."""
    freeze(patch, case.now)
    assert invoke() == case.now + 168 * HOUR


def lead_offsets(case, invoke, patch):
    """``reminder_offsets``: lead hours become NEGATIVE ABSOLUTE seconds before the start, never calendar days."""
    space = NS(booking_reminder_lead_hours=[24, 2, 1], event_reminder_lead_hours=[], maintenance_reminder_lead_hours=[48])
    assert invoke(space, "booking") == (-86400, -7200, -3600)
    assert invoke(space, "event") == ()
    assert invoke(space, "maintenance") == (-172800,)


def telemetry_windows(case, invoke, patch):
    """``windows``: the three retention tiers are fixed elapsed durations (24 h / 7 d / 90 d), never local days."""
    with override_settings(ADAPTER_TELEMETRY_RAW_HOURS=24, ADAPTER_TELEMETRY_MINUTE_DAYS=7,
                           ADAPTER_TELEMETRY_QUARTER_DAYS=90):
        assert invoke() == {"raw": 24 * HOUR, "minute": 168 * HOUR, "quarter": 2160 * HOUR}


def staff_display_range(case, invoke, patch):
    """``display_range``: the whole LOCAL day(s) a window touches, in the space's zone (DST days are 23/25 h)."""
    start, end = case.bounds
    space = case.space()
    following = local_midnight(case.date + 2 * ONE_DAY)
    assert invoke(space, start + HOUR, end - HOUR) == (start, end)
    assert invoke(space, start, end - EDGE) == (start, end)
    # c04766918: the end is exclusive, so ending exactly at local midnight does not touch the next day.
    assert invoke(space, start, end) == (start, end)
    assert invoke(space, start, end + EDGE) == (start, following)
    assert invoke(space, start - EDGE, start) == (local_midnight(case.date - ONE_DAY), start)
    assert invoke(space, start - EDGE, start + EDGE) == (local_midnight(case.date - ONE_DAY), end)
    assert invoke(space, start, end + HOUR) == (start, following)  # a window ending inside the next day takes that day


def month_buckets(case, invoke, patch):
    """``_buckets``: month buckets break at the space's LOCAL midnight of the 1st (a UTC wall time is off an hour)."""
    space = case.space()
    day = case.date
    second = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
    third = (second + timedelta(days=32)).replace(day=1)
    first, last = local_midnight(day), local_midnight(third + 9 * ONE_DAY)
    assert invoke((first, last), "month", space) == [
        (first, local_midnight(second)), (local_midnight(second), local_midnight(third)), (local_midnight(third), last)]
    assert invoke((first, last), "day", space) == [(first, last)]
    assert invoke(None, "month", space) == [(None, None)]
    assert invoke((first, None), "month", space) == [(first, None)]


def membership_standing(case, invoke, patch):
    """``standing``: upcoming -> active -> grace -> lapsed at the exact instants of a term (grace is an instant too)."""
    from apps.makerspaces.membership_term_history import TermStanding

    start, end = case.bounds
    grace = end + ONE_DAY
    term = NS(status="active", starts_at=start, ends_at=end, grace_until=grace)
    for at, want in ((start - EDGE, TermStanding.UPCOMING), (start, TermStanding.ACTIVE), (end - EDGE, TermStanding.ACTIVE),
                     (end, TermStanding.GRACE), (grace - EDGE, TermStanding.GRACE), (grace, TermStanding.LAPSED)):
        assert invoke(term, at) == want, at
    assert invoke(NS(status="cancelled", starts_at=start, ends_at=end, grace_until=grace), end) == TermStanding.CANCELLED


def standing_label(case, invoke, patch):
    """``_standing``: an active, dated term turns ``ending_soon`` once it ends within 30 ELAPSED days."""
    start, end = case.bounds
    term = NS(status="active", starts_at=start - 400 * ONE_DAY, ends_at=end, grace_until=end + ONE_DAY, is_lifetime=False)
    month = 30 * 24 * HOUR
    assert invoke(term, end - month - EDGE) == "active"
    assert invoke(term, end - month) == "ending_soon"
    assert invoke(term, end) == "grace"
    assert invoke(NS(**{**vars(term), "is_lifetime": True}), end - month) == "active"
    assert invoke(None, end) == "no_term"


def watch_liveness(case, invoke, patch):
    """``_live``: a watch session is live strictly BEFORE its expiry; at the instant it ends (409 ``watch_ended``)."""
    from apps.devices.models import AdapterWatch
    from apps.devices.services_adapter_core import AdapterError

    end = case.bounds[1]
    from apps.devices import services_adapter_media as module
    # Who may still look is checked after the expiry rule and is not under proof here.
    patch.setattr(module, "require_live_viewer", lambda *args, **kwargs: None)
    patch.setattr(module, "watch_job_id", lambda *args, **kwargs: None)
    row = NS(pk=0, status=AdapterWatch.Status.ACTIVE, expires_at=end, viewer=None, binding=NS(device=None))
    freeze(patch, end - EDGE)
    invoke(row)
    for at in (end, end + EDGE):
        freeze(patch, at)
        try:
            invoke(row)
        except AdapterError as error:
            assert error.status_code == 409, at
        else:
            raise AssertionError(("expired watch accepted", at))


_WITNESSES = (
    ("operations.dashboard_handover", "_day_end", handover_day_end),
    ("operations.reports_channel_usage", "_period", channel_period),
    ("managed_hosting.serializers", "HostingInvoiceSerializer.get_overdue", invoice_overdue),
    ("payments.serializers", "MemberPaymentSerializer.get_due_date", payment_due_date),
    ("payments.serializers_reconciliation", "PaymentReconciliationSerializer.get_due_date", payment_due_date),
    ("payments.document_snapshot", "local_date", document_local_date),
    ("hosting_requests.serializers", "HostingInvitationSerializer.get_display_status", invitation_status),
    ("hardware_requests.replay_recovery_serializers", "ReplayRecoverySerializer.get_retained_until", replay_retained_until),
    ("makerspaces.limits_usage", "_local_day_bounds_for", local_day_of_now),
    ("makerspaces.resource_grants_models", "invite_expiry", invite_expiry),
    ("makerspaces.reminder_policy", "reminder_offsets", lead_offsets),
    ("devices.services_adapter_history", "windows", telemetry_windows),
    ("bookings.staff_availability", "display_range", staff_display_range),
    ("makerspaces.reports_join_funnel", "_buckets", month_buckets),
    ("makerspaces.membership_term_history", "standing", membership_standing),
    ("operations.reports_membership_l4_lists", "_standing", standing_label),
    ("devices.services_adapter_media", "_live", watch_liveness),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness in _WITNESSES}
DATABASE_CASES = {key("devices.services_adapter_media", "_live")}
