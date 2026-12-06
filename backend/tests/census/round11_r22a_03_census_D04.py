"""Round 22A shard 03 (decisions 627, 760): managed hosting invoices and platform counters, API client telemetry.

Platform invoices and quotas are a DEPLOYMENT calendar (``TIME_ZONE = UTC``; the operator bills in its own day and month), not a tenant day - each proof states the UTC boundary and the NEW YORK day
is shown never to move it. A hosted space's invoice reminders are the opposite: they read the SPACE-local day (``ZoneInfo(makerspace.timezone)``).

* ``billing.enforce_overdue``      an invoice is overdue when ``due_on < today - grace`` with ``today`` the platform date: read-only is set from the first UTC midnight past the grace
* ``billing.lift_if_settled``      the same predicate seen from the other side: read-only is lifted only while NO invoice is overdue
* ``online.settle``                the receipt's ``received_on`` is the platform date of the settling instant
* ``billing_notices.sweep``        reminder milestones follow the SPACE-local day: ``due_on`` 8 days out reaches the 7 day reminder at LOCAL midnight; the day after ``due_on`` is the first overdue notice
* ``platform_limits.note_reached``  the once-per-month audit key is the platform UTC month (``YYYY-MM``) of the instant
* ``space_quotas.tell_managers``    the notified month is the platform UTC month
* ``apiclients.telemetry._record_observation``  newest observation per client per UTC MINUTE (one write per minute; the stored instant is the observation clock)
"""
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.core.cache import cache
from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, stamp
from tests.census.round11_r22a_world_census_D04 import DAY, EDGE, freeze, mk_world
from tests.census.scenarios_census_D04 import key

GRACE = 3


def _k(module, name):
    return key(module, name)


def utc_midnight(case):
    """The first UTC midnight after the scenario day, with the UTC dates seen at ``-1us / 0 / +1us``."""
    mid = datetime(case.date.year, case.date.month, case.date.day, tzinfo=UTC) + DAY
    return mid, (case.date, case.date + DAY, case.date + DAY)


def _hosting(patch):
    from apps.managed_hosting.models import PlatformHostingBillingSettings
    patch.setattr(settings, "MANAGED_PLANS_ENABLED", True)
    row = PlatformHostingBillingSettings.load()
    row.auto_enforce_enabled, row.grace_days = True, GRACE
    row.save()


def _invoice(space, due, **extra):
    from apps.managed_hosting.models import HostingInvoice
    return fill(HostingInvoice, {}, makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name=space.name, amount_minor=500, currency="USD",
                description="Hosting", due_on=due, status="open", **extra)


def _read_only(space):
    from apps.space_controls.models import SpaceControlState
    state = SpaceControlState.objects.filter(makerspace=space).first()
    return state is not None and state.read_only_source == "payment_overdue"


def enforce_overdue(invoke, case, patch):
    _hosting(patch)
    mid, days = utc_midnight(case)
    for at, today in zip((mid - EDGE, mid, mid + EDGE), days, strict=True):
        space = mk_world(case).space
        _invoice(space, case.date - timedelta(days=GRACE))  # overdue strictly after due_on + grace
        freeze(patch, at)
        invoke()
        assert _read_only(space) is (today > case.date), (case.name, at)


def lift_if_settled(invoke, case, patch):
    from apps.managed_hosting import billing
    from apps.space_controls.models import SpaceControlState
    from apps.space_controls.services_access import set_read_only
    _hosting(patch)
    mid, days = utc_midnight(case)
    for at, today in zip((mid - EDGE, mid, mid + EDGE), days, strict=True):
        space = mk_world(case).space
        _invoice(space, case.date - timedelta(days=GRACE))
        set_read_only(None, space.pk, billing.OVERDUE_REASON, source=SpaceControlState.ReadOnlySource.PAYMENT_OVERDUE)
        freeze(patch, at)
        invoke(space.pk)
        assert _read_only(space) is (today > case.date), (case.name, at)  # still overdue only after the platform midnight


def settle(invoke, case, patch):
    from apps.managed_hosting.models import HostingInvoiceReceipt
    mid, days = utc_midnight(case)
    for at, today in zip((mid - EDGE, mid, mid + EDGE), days, strict=True):
        space = mk_world(case).space
        row = _invoice(space, case.date)
        freeze(patch, at)
        event = {"invoice_id": row.pk, "amount_minor": row.amount_minor, "currency": row.currency, "method": "online_stripe", "reference": "r22a-" + uuid4().hex[:8]}
        assert invoke(event) is True, (case.name, at)
        assert HostingInvoiceReceipt.objects.get(invoice=row).received_on == today, (case.name, at)  # the platform date, never the New York day


def invoice_sweep(invoke, case, patch):
    from apps.managed_hosting import billing_notices
    patch.setattr(settings, "MANAGED_PLANS_ENABLED", True)
    sent = []
    patch.setattr(billing_notices, "notify", lambda row, kind, slot=None: sent.append((row.pk, kind, slot)) or object())
    end = case.bounds[1]
    for at, local_midnight_passed in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        space = mk_world(case).space
        sent.clear()
        far = _invoice(space, case.date + 8 * DAY)  # 8 local days out: silent until the 7 day milestone
        ahead = _invoice(space, case.date)         # due today: due:1, the day after it is the first overdue notice
        stamp(far, created_at=case.bounds[0] - 30 * DAY)
        stamp(ahead, created_at=case.bounds[0] - 30 * DAY)
        invoke(at)
        got = {pk: (kind, slot) for pk, kind, slot in sent if pk in (far.pk, ahead.pk)}
        assert got.get(far.pk) == (("due_soon", "due:7") if local_midnight_passed else None), (case.name, at)
        assert got[ahead.pk] == (("overdue", "overdue:1") if local_midnight_passed else ("due_soon", "due:1")), (case.name, at)


def note_reached(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.managed_hosting import platform_limits
    month_edge = datetime(case.date.year + (case.date.month == 12), case.date.month % 12 + 1, 1, tzinfo=UTC)
    for at in (month_edge - EDGE, month_edge):
        space = mk_world(case).space
        freeze_module(patch, platform_limits, at)
        invoke(space, "platform_payments_monthly_count")
        invoke(space, "platform_payments_monthly_count")  # once per (space, key, month)
        rows = AuditLog.objects.filter(action="platform_credential_limit.reached", makerspace=space)
        assert [row.meta["period"] for row in rows] == [at.strftime("%Y-%m")], (case.name, at)


def tell_managers(invoke, case, patch):
    from apps.managed_hosting import limit_notices, space_quotas
    month_edge = datetime(case.date.year + (case.date.month == 12), case.date.month % 12 + 1, 1, tzinfo=UTC)
    seen = []
    patch.setattr(limit_notices, "notify_reached", lambda space, k, period, label, quota=False: seen.append((space.pk, k, period, quota)))
    for at in (month_edge - EDGE, month_edge):
        space = mk_world(case).space
        freeze_module(patch, space_quotas, at)
        seen.clear()
        invoke(NS(makerspace_id=space.pk, key="events_monthly"))
        assert seen == [(space.pk, "events_monthly", at.strftime("%Y-%m"), True)], (case.name, at)


def record_observation(invoke, case, patch):
    from apps.apiclients import telemetry
    patch.setattr(telemetry, "get_redis_client", lambda: None)
    client = "r22a-" + uuid4().hex[:10]
    stamp_value = int(case.now.timestamp())
    t0 = datetime.fromtimestamp(stamp_value - stamp_value % 60 + 60, tz=UTC)
    request = NS(META={"REMOTE_ADDR": "203.0.113.9"}, headers={})
    last = telemetry._last_key("signed", client)
    cache.delete(last)

    def observed():
        raw = cache.get(last)
        return None if raw is None else datetime.fromisoformat(json.loads(raw)["timestamp"])
    for at, expected in ((t0 - EDGE, t0 - EDGE), (t0, t0), (t0 + EDGE, t0)):
        freeze(patch, at)
        invoke("signed", request, client)
        assert observed() == expected, (case.name, at)  # one write per UTC minute: t0 + 1us is the same minute as t0


def _case(module, name, run):
    return _k(module, name), callable_case(_k(module, name), run)


CASES = dict((
    _case("managed_hosting.billing", "enforce_overdue", enforce_overdue),
    _case("managed_hosting.billing", "lift_if_settled", lift_if_settled),
    _case("managed_hosting.online", "settle", settle),
    _case("managed_hosting.billing_notices", "sweep", invoice_sweep),
    _case("managed_hosting.platform_limits", "note_reached", note_reached),
    _case("managed_hosting.space_quotas", "tell_managers", tell_managers),
    _case("apiclients.telemetry", "_record_observation", record_observation),
))
DATABASE_CASES = set(CASES) - {_k("apiclients.telemetry", "_record_observation")}
