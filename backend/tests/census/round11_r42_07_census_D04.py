"""Round 42 shard 07: venue fees of events that are over or were moved later, and the date in the mail about a
changed payment account and who it goes to.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils import formats

from tests.census.round11_r40a_00_census_D04 import Rows, STEPS, case_of, freeze, no_db, nothing, row, table


class _Annotated(Rows):
    def annotate(self, **kwargs):
        return self


def _fee(pk, module, space, ends_at, **fields):
    event = NS(status=module.Event.Status.PUBLISHED, ends_at=ends_at)
    base = dict(makerspace=space, status=module.EventVenueFee.Status.CONFIGURED, charge_retry_blocked=False,
                updated_at=ends_at - timedelta(days=9), last_charge_error="", event=event, payer_id=1)
    return row(pk, **{**base, **fields})


def stopped(invoke, case, patch):
    from apps.events import venue_fee_stopped as module
    no_db(patch)
    space = row(1)
    before = case.now - timedelta(hours=1)
    fees = [_fee(i, module, space, case.now + step) for i, step in enumerate(STEPS, 1)]
    fees += [_fee(3 + i, module, space, case.now - timedelta(days=1), updated_at=before + step)
             for i, step in enumerate(STEPS, 1)]
    table(patch, module.EventVenueFee, *fees, kind=_Annotated)
    table(patch, module.AuditLog)
    priced = []
    patch.setattr(module, "charge_tracking_enabled", lambda *a: True)
    patch.setattr(module, "lock_makerspaces", nothing)
    patch.setattr(module, "_owed", lambda space, rows: priced.extend(sorted(r.pk for r in rows)) or [])
    patch.setattr(module, "_mark", nothing)
    invoke(space, before=before, now=case.now)
    assert priced == [1, 2, 4], (case.name, priced)  # over once the end is reached; changed strictly before the pass


def resumed(invoke, case, patch):
    from apps.events import venue_fee_stopped as module
    no_db(patch)
    space = row(1)
    fees = [_fee(i, module, space, case.now + step, charge_retry_blocked=True) for i, step in enumerate(STEPS, 1)]
    table(patch, module.EventVenueFee, *fees)
    patch.setattr(module, "lock_makerspaces", nothing)
    invoke(space, now=case.now)
    assert [fee.charge_retry_blocked for fee in fees] == [True, True, False], case.name


def changed_account_mail(invoke, case, patch):
    from apps.payments import account_change_mail as module
    patch.setattr(module, "_who", lambda *args: "Somebody")
    for zone in ("Asia/Kolkata", "America/New_York"):
        space = NS(name="Lab", timezone=zone)
        at = case.now.astimezone(ZoneInfo(zone))
        _, body = invoke(space, NS(created_at=case.now, meta={"provider": "stripe"}), None)
        assert f"{formats.date_format(at, 'DATETIME_FORMAT')} {at.tzname()}" in body, (case.name, zone, body)


def told_of_the_change(invoke, case, patch):
    from apps.payments import account_change_mail as module
    freeze(case, patch)
    person = lambda pk, held: NS(pk=pk, email="a@example.test", email_verified_at=case.now, held_since=held)
    patch.setattr(module, "_platform_admins", lambda: [person(9, case.now)])
    for step, settled in zip(STEPS, (True, True, False)):  # another manager counts once the role is a week old
        manager = person(2, case.now - timedelta(days=7) + step)
        patch.setattr(module, "_manager_accounts", lambda space: [manager])
        assert [u.pk for u in invoke(NS(), NS(pk=1))] == ([2] if settled else [2, 9]), (case.name, step)
    settled = person(2, case.now - timedelta(days=30))
    patch.setattr(module, "_manager_accounts", lambda space: [settled])
    assert [u.pk for u in invoke(NS(), NS(pk=2))] == [2, 9], case.name  # the manager who made the change


CASES = dict((
    case_of("events.venue_fee_stopped", "stop_over_events", stopped),
    case_of("events.venue_fee_stopped", "resume_moved_events", resumed),
    case_of("payments.account_change_mail", "_text", changed_account_mail),
    case_of("payments.account_change_mail", "recipients", told_of_the_change),
))
