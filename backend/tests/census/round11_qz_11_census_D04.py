"""Round 11 lane qz (decision 760, round 3), shape "shop order windows and stamps" plus the schedule sweep.

Window rows decide at a stored instant: a return is refused once ``now > paid_at + returns_window_days``
(inclusive at the last instant), an uncollected order may be cancelled once ``now >= paid_at + uncollected days``,
an unpaid online order lapses at ``expires_at`` (``<=``), a reminder or scheduled step is owed while the schedule
instant is strictly ahead. Stamp rows record the exact clock instant. All of them are absolute instants at the
scenario's New York day end, never a local midnight. Notices, webhooks and mail are stubbed.
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

from tests.census.adapters.d04_probes import Entry, register
from tests.census.round11_qz_08_census_D04 import state_model
from tests.census.round11_qz_09_census_D04 import order, prepare, reset_orders, stub_messages

OK, NO, ALWAYS = "ok", "refused", ("ok", "ok", "ok")


def settings_row(ctx, **values):
    from apps.shop.models import ShopSettings
    ShopSettings.objects.update_or_create(makerspace=ctx.space, defaults=values)


def reset_all(ctx):
    from apps.shop.models import ShopCashSession
    reset_orders(ctx)
    ShopCashSession.objects.filter(makerspace=ctx.space).delete()
    settings_row(ctx, returns_window_days=14, uncollected_cancel_days=30)


def refused_code(call, code):
    """The window branch refuses with a typed code; reaching any other line means the window let it through."""
    from apps.shop.errors import ShopRefused
    try:
        call()
    except ShopRefused as error:
        return NO if error.code == code else "proceeded"
    except Exception:  # noqa: BLE001 - past the window the function goes on to do real work
        return "proceeded"
    return "proceeded"


def record_return(invoke, ctx, at):
    stub_messages(ctx)
    target = order(ctx, paid_at=ctx.end - timedelta(days=14))
    return refused_code(lambda: invoke(target, actor=ctx.actor, rows=[]), "return_window_closed")


def cancel_uncollected(invoke, ctx, at):
    stub_messages(ctx)
    target = order(ctx, paid_at=ctx.end - timedelta(days=30))
    return refused_code(lambda: invoke(target, actor=ctx.actor), "order_not_cancellable")


def unpaid(ctx, **values):
    from apps.shop.models import ShopOrder
    return order(ctx, **{"status": ShopOrder.Status.HELD, "channel": ShopOrder.Channel.ONLINE, **values})


def lapse(invoke, ctx, at):
    stub_messages(ctx)
    target = unpaid(ctx, expires_at=ctx.end)
    return NO if invoke(target.pk).status == "held" else "lapsed"


def close_unpaid(invoke, ctx, at):
    return invoke(unpaid(ctx), ctx.actor, "buyer")


def close_unpaid_after(ctx, at, outcome, value):
    assert (value.status, value.closed_at, value.close_reason) == ("cancelled", at, "buyer"), at


def settle(invoke, ctx, at):
    from apps.shop import notices
    stub_messages(ctx)
    ctx.patch.setattr(notices, "staff_notice", lambda *args, **kwargs: None)
    return invoke(unpaid(ctx), actor=ctx.actor)


def settle_after(ctx, at, outcome, value):
    assert value.status in ("paid", "unfulfilled") and value.paid_at == at, at


def paid_and_collected(invoke, ctx, at):
    target = order(ctx)
    invoke(target, ctx.actor)
    return target


def collected_after(ctx, at, outcome, value):
    assert (value.status, value.paid_at, value.collected_at) == ("collected", at, at), at


def receipt(invoke, ctx, at):
    return invoke(None, "cash", "R" * 80, None)


def receipt_after(ctx, at, outcome, value):
    assert value == {"method": "cash", "reference": "R" * 64, "received_at": at}, at  # the default is "now"


def session(ctx, status):
    from apps.shop.models import ShopCashSession
    return ShopCashSession.objects.create(makerspace=ctx.space, currency="INR", opening_float=Decimal("0"),
                                          opened_by=ctx.actor, status=status)


def close_cash(invoke, ctx, at):
    return invoke(session(ctx, "open"), actor=ctx.actor, counted_cash="0")


def close_cash_after(ctx, at, outcome, value):
    assert (value.status, value.closing_at, value.closed_at) == ("closed", at, at), at


def finish_cash(invoke, ctx, at):
    target = session(ctx, "closing")
    target.counted_cash = target.expected_cash = target.variance = Decimal("0")
    target.closed_by = ctx.actor
    # ``_finish`` saves only the closing columns; the CHECK ``shop_cash_session_closed_shape`` wants the count
    # already stored, exactly as ``close_cash`` stores it before it calls ``_finish``.
    target.save(update_fields=["counted_cash", "expected_cash", "variance", "closed_by"])
    return invoke(target, ctx.actor)


def finish_after(ctx, at, outcome, value):
    assert (value.status, value.closed_at) == ("closed", at), at


# --- schedule sweep / reminder ---------------------------------------------------------------------------------
def schedule_ctx(case):
    ctx = prepare(case)
    ctx.start = case.bounds[0]
    return ctx


def reset_schedule(ctx):
    state_model().objects.update_or_create(makerspace=ctx.space, defaults={
        "archive_on": ctx.end, "purge_due_at": None, "reminders_sent": [], "scheduled_by": None})


def stub_mail(ctx):
    from apps.space_controls import schedule_mail
    ctx.patch.setattr(schedule_mail, "schedule_manager_mail", lambda *args, **kwargs: None)


def run_schedules(invoke, ctx, at):
    stub_mail(ctx)
    counts = invoke(now=at)
    return NO if counts["reminded"] == 0 else counts


def send_reminder(invoke, ctx, at):
    stub_mail(ctx)
    return invoke(state_model().objects.select_related("makerspace").get(makerspace=ctx.space), now=at)


def table():
    return (
        Entry("shop.services_returns", "record_return", prepare, reset_all, record_return, (OK, OK, NO), (),
              refused_value=NO),
        Entry("shop.services_orders", "cancel_uncollected", prepare, reset_all, cancel_uncollected, (NO, OK, OK), (),
              refused_value=NO),
        Entry("shop.services_orders", "lapse", prepare, reset_all, lapse, (NO, OK, OK), (), refused_value=NO),
        Entry("shop.services_orders", "_close_unpaid", prepare, reset_all, close_unpaid, ALWAYS, (),
              after=close_unpaid_after),
        Entry("shop.settlement", "settle_locked", prepare, reset_all, settle, ALWAYS, (), after=settle_after),
        Entry("shop.services_pos", "_paid_and_collected", prepare, reset_all, paid_and_collected, ALWAYS, (),
              after=collected_after),
        Entry("shop.services_pos", "_receipt", prepare, reset_all, receipt, ALWAYS, (), after=receipt_after),
        Entry("shop.services_cash", "close_cash", prepare, reset_all, close_cash, ALWAYS, (),
              after=close_cash_after),
        Entry("shop.services_cash", "_finish", prepare, reset_all, finish_cash, ALWAYS, (), after=finish_after),
        Entry("space_controls.tasks", "run_schedules", schedule_ctx, reset_schedule, run_schedules, (OK, NO, NO), (),
              refused_value=NO),
        Entry("space_controls.schedule_mail", "send_reminder", schedule_ctx, reset_schedule, send_reminder,
              (OK, NO, NO), (), refused_value=False),
        Entry("space_controls.schedule_mail", "_send_reminder_locked", schedule_ctx, reset_schedule, send_reminder,
              (OK, NO, NO), (), refused_value=False),
    )


CASES, DATABASE_CASES = register(table())
