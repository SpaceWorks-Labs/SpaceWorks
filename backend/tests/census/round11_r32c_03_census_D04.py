"""Round 32 lane C, shard 03 (decisions 627, 760, 1016): payments - refund poll flag, connect stamps and the finance ledger by LOCAL day.

A persisted New York world (``mk_world``); money rows come through the real services (``ledger_api.record_receipt`` writes the ledger; the
refund poll proof uses a pending refund, which carries no settlement).

* ``gateway_poll._poll_refund``  a refund still pending after more than ``REFUND_FLAG_AFTER`` (1 ELAPSED day, STRICT) is flagged once for staff: nothing at ``end - 1us`` and ``end``, flagged at ``end + 1us``
* ``models_settings.MakerspacePaymentSettings.save``  a change of the connect status stamps ``connect_status_updated_at`` and a new connect account stamps ``connect_account_assigned_at`` with the call instant
* ``ledger_api._record``  an entry with no explicit date lands on the space's LOCAL today (``local_now``): the day before ``end`` at ``end - 1us``, the next local day at ``end``
* ``finance_rows._ledger_rows``  an entry sits at the LOCAL midnight of its ``entry_date`` and is in a calendar window iff that instant is inside it (window ``[date, date + 1)``)
* ``reports_finance_ledger.build_income_spending``  entries are bucketed by the space-local month of that instant: the scenario day and the day after fall in the months a local calendar gives
"""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world, stamp
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
NY = ZoneInfo("America/New_York")


def refund_poll(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.payments import gateway_poll
    from apps.payments import resolution
    from apps.payments.gateway_poll import REFUND_FLAG_AFTER
    from apps.payments.models import Donation, Payment, Refund
    end = case.bounds[1]
    for at, flagged in ((end - EDGE, False), (end, False), (end + EDGE, True)):
        world = mk_world(case)
        gift = fill(Donation, world.ctx, makerspace=world.space, amount=Decimal("5"), currency="usd", status="pending", donor=None)
        payment = fill(Payment, world.ctx, makerspace=world.space, status="pending", subject_type="donation", subject_id=gift.pk,
                       amount=Decimal("5"), currency="usd", member=None, created_by=world.actor)
        refund = fill(Refund, world.ctx, payment=payment, status="pending", provider="stripe", amount=Decimal("1"), currency="usd", created_by=world.actor)
        stamp(refund, created_at=end - REFUND_FLAG_AFTER)  # the row keeps ONE age; only the clock moves
        refund = Refund.objects.get(pk=refund.pk)  # stamp is a queryset UPDATE: the function reads the instance
        patch.setattr(resolution, "source_for_payment", lambda payment: None)  # no provider: the poll learns nothing
        result = invoke(refund, at)
        assert result is False, (case.name, at)
        seen = AuditLog.objects.filter(action="payment.refund_pending_flagged", target_id=str(payment.pk), meta__refund_id=refund.pk).exists()
        assert seen is flagged, (case.name, at, seen)
    assert gateway_poll.REFUND_FLAG_AFTER == timedelta(days=1)


def connect_stamps(invoke, case, patch):
    """``save`` is a model method: ``invoke(row)`` runs the real one on the changed instance."""
    from apps.payments.models_settings import MakerspacePaymentSettings
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        world = mk_world(case)
        row, _ = MakerspacePaymentSettings.objects.get_or_create(makerspace=world.space, defaults={"default_currency": "usd"})
        row = MakerspacePaymentSettings.objects.get(pk=row.pk)
        other = next(value for value in MakerspacePaymentSettings.ConnectStatus.values if value != row.connect_status)
        freeze(patch, at)
        row.connect_status = other
        row.connect_account_id = "acct_" + uuid4().hex[:16]
        invoke(row)
        stored = MakerspacePaymentSettings.objects.get(pk=row.pk)
        assert stored.connect_status_updated_at == at, (case.name, at, stored.connect_status_updated_at)
        assert stored.connect_account_assigned_at == at, (case.name, at, stored.connect_account_assigned_at)


def receipt(space, actor, amount, entry_date, tag):
    from apps.payments import ledger_api
    return ledger_api.record_receipt(space, "donations", None, amount, "usd", "cash", tag, None, "manual", "", actor,
                                     category="donation", entry_date=entry_date)


def record_today(invoke, case, patch):
    from apps.makerspaces import local_time
    from apps.payments import ledger_api
    from apps.payments.models_ledger_entries import LedgerEntry
    world = mk_world(case)
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        freeze_module(patch, local_time, at)  # ``local_now`` reads ``datetime.now(UTC)``, not ``timezone.now``
        entry = invoke(LedgerEntry.Kind.RECEIPT, world.space, "donations", None, "7.00", "usd", "cash", "R" + uuid4().hex[:8],
                       ledger_api._staged_receipt(world.space, None), "manual", "", world.actor,
                       category="donation", description="", entry_date=None, counterparty="", event=None)
        assert entry.entry_date == at.astimezone(NY).date(), (case.name, at, entry.entry_date)


def _window(case):
    from apps.operations.report_date_ranges import CalendarDateRange
    return CalendarDateRange(case.bounds, labels=(case.date, case.date + DAY))


def ledger_rows(invoke, case, patch):
    world = mk_world(case)
    before, inside, after = (receipt(world.space, world.actor, amount, day, "L" + str(index))
                             for index, (amount, day) in enumerate((("1.00", case.date - DAY), ("2.00", case.date), ("4.00", case.date + DAY))))
    rows = list(invoke(world.space, _window(case)))
    assert [row.row_id for row in rows] == [f"ledger:{inside.pk}"], (case.name, [row.row_id for row in rows])
    assert rows[0].at == case.bounds[0] and rows[0].amount == Decimal("2.00"), (case.name, rows[0].at)
    assert {before.pk, after.pk}.isdisjoint({int(row.row_id.split(":")[1]) for row in rows})


def income_spending(invoke, case, patch):
    world = mk_world(case)
    receipt(world.space, world.actor, "10.00", case.date, "I1")
    receipt(world.space, world.actor, "20.00", case.date + DAY, "I2")
    records = invoke(world.space.pk).records
    expected = {}
    for amount, day in ((Decimal("10.00"), case.date), (Decimal("20.00"), case.date + DAY)):
        expected[day.strftime("%Y-%m")] = expected.get(day.strftime("%Y-%m"), Decimal("0")) + amount
    got = {row["month"]: row["other_income"] for row in records if row["domain"] == "donations" and row["currency"] == "usd"}
    assert got == expected, (case.name, got, expected)


_P, _S, _R, _L, _I = (key("payments.gateway_poll", "_poll_refund"), key("payments.models_settings", "MakerspacePaymentSettings.save"),
                      key("payments.ledger_api", "_record"), key("payments.finance_rows", "_ledger_rows"),
                      key("payments.reports_finance_ledger", "build_income_spending"))
CASES = {_P: callable_case(_P, refund_poll), _S: callable_case(_S, connect_stamps), _R: callable_case(_R, record_today),
         _L: callable_case(_L, ledger_rows), _I: callable_case(_I, income_spending)}
DATABASE_CASES = set(CASES)
