"""Lot E, shard 03: more payment limits, no database. Rows are stand-ins that evaluate the app's own lookups."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.r40de_rows_census_D04 import ATOMIC, Rows, no_transactions
from tests.census.scenarios_census_D04 import EDGE

HOUR = timedelta(hours=1)


def _around(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def debit_receipt(case, patch):
    """The desk entry asks whether the plan had lapsed when the money came in, to the exact instant."""
    from apps.makerspaces import membership_plan_promise as promise
    from apps.payments import checkout_subject as subject, settlement_supersede
    from apps.payments.models import Payment
    seen = []
    patch.setattr(subject, "debits", NS(pending=lambda payment: False))
    patch.setattr(settlement_supersede, "confirming", lambda: False)
    patch.setattr(promise, "lapsed_for", lambda payment, at: bool(seen.append(at)))
    payment = NS(subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST)

    def pick(_result):
        got = list(seen)
        seen.clear()
        return got

    now = case.bounds[1]
    for at in _around(case):
        freeze(patch, at)
        yield (payment,), {}, [at], pick
        yield (payment, now - DAY), {}, [now - DAY], pick


def debit_started(case, patch):
    from apps.payments import debits
    from apps.payments.models import Payment
    entries = []
    patch.setattr(debits, "transaction", ATOMIC)
    patch.setattr(debits, "lock_makerspace", lambda *a, **k: None)
    patch.setattr(debits, "started_at", lambda payment: None)
    patch.setattr(debits.audit, "record", lambda *a, **k: entries.append((k["target"].pk, k["meta"]["at"])))
    patch.setattr(Payment, "objects", Rows([
        NS(pk=1, makerspace_id=123, status=Payment.Status.PENDING, makerspace="own"),
        NS(pk=2, makerspace_id=999, status=Payment.Status.PENDING, makerspace="other")]))

    def pick(_result):
        got = list(entries)
        entries.clear()
        return got

    end = case.bounds[1]
    for at, seconds in ((end - EDGE, int(end.timestamp()) - 1), (end, int(end.timestamp())),
                        (end + EDGE, int(end.timestamp()))):
        freeze(patch, at)
        yield (1, 123), {}, [(1, seconds)], pick
        yield (1, 123), {"at": 41}, [(1, 41)], pick
        yield (2, 123), {}, [], pick


def due_perks(case, patch):
    from apps.payments.donations import tasks
    from apps.payments.donations.models import SponsorPerk
    today = case.date
    limit = today + timedelta(days=tasks.PERK_NOTICE_DAYS)

    def perk(pk, due, **changes):
        row = dict(pk=pk, sponsor=NS(archived_at=None), fulfilled_at=None, reminded_on=None, due_on=due)
        return NS(**{**row, **changes})

    patch.setattr(SponsorPerk, "objects", Rows([
        perk(1, limit - timedelta(days=1)), perk(2, limit), perk(3, limit + timedelta(days=1)), perk(4, None),
        perk(5, today, fulfilled_at=case.bounds[0]), perk(6, today, reminded_on=today),
        perk(7, today, sponsor=NS(archived_at=case.bounds[0]))]))
    assert tasks.PERK_NOTICE_DAYS == 7
    yield (today,), {}, [1, 2], lambda found: [row.pk for row in found]


def payee_delete(case, patch):
    """A payee's details are erased from the instant ``purge_due_at`` is reached, and no hold is in the way."""
    from apps.payments.event_payouts import eligibility_workflow, payee_workflow as workflow, queries
    patch.setattr(workflow, "record", lambda *a, **k: None)
    patch.setattr(queries, "paid", lambda obligation: 0)
    due = case.bounds[1]
    obligation = NS(pk=1, state="open", approved_minor=0, makerspace=None, version=4, save=lambda **kwargs: None)
    context = NS(replay=None, cas=lambda: None, obligation=obligation, actor="owner", finish=lambda: "done")
    patch.setattr(workflow, "command", lambda **kwargs: nullcontext(context))
    state = {}
    patch.setattr(workflow, "current", lambda obligation, lock=False: state["row"])

    def outcome(row):
        def pick(result):
            return result, row.state, row.details, row.purged_at
        return pick

    for now, held, purged in ((due - EDGE, False, False), (due, False, True), (due + EDGE, False, True),
                              (due + DAY, True, False)):
        patch.setattr(eligibility_workflow, "retention_held", lambda obligation, held=held: held)
        freeze(patch, now)
        state["row"] = row = NS(pk=2, obligation_id=1, state="revoked", entries=NS(exists=lambda: False),
                                purge_due_at=due, details="secret", version=0, purged_at=None, save=lambda **k: None)
        data = {"request": "r", "obligation_id": 1, "data": {}}
        if purged:
            yield (), data, ("done", "purged", "", now), outcome(row)
        else:
            yield (), data, Exception, None
            assert (row.state, row.details) == ("revoked", "secret"), (case.name, now)


def owner_actions(case, patch):
    from apps.payments.event_payouts import eligibility_workflow, payee_workflow, queries
    end = case.bounds[1]
    row = NS(state="superseded", purge_due_at=end, entries=NS(exists=lambda: False))
    patch.setattr(payee_workflow, "current", lambda obligation, **_more: row)
    patch.setattr(eligibility_workflow, "retention_held", lambda obligation: False)
    obligation = NS(state="open", approved_minor=100)
    for at, deletable in zip(_around(case), (False, True, True)):
        freeze(patch, at)
        wanted = ["read", "payee_submit", "payee_reveal"] + (["payee_delete"] if deletable else [])
        yield (obligation,), {"request": "r", "owner": True, "effective_paid": 100}, wanted, None
    yield (obligation,), {"request": None, "owner": True}, [], None


def back_off(case, patch):
    """The next try is counted from the later of the sweep's instant and the clock."""
    from apps.payments import refund_dispatch_lookup as lookup
    from apps.payments.models import Refund
    patch.setattr(lookup, "transaction", ATOMIC)
    patch.setattr(lookup.AuditLog, "objects", Rows([NS(
        makerspace_id=123, target_type="payments.payment", target_id="7",
        action="payment.refund_dispatch_blocked", meta__refund_id=1, meta__reason="why",
        meta=NS(refund_id=1, reason="why"))]))
    end = case.bounds[1]

    def stored(at, now):
        refund = NS(pk=1, external_refund_id="", dispatch_attempted_at=None, payment=NS(pk=7, makerspace_id=123))
        row = NS(pk=1, dispatch_requested=True, status=Refund.Status.PENDING, external_refund_id="",
                 dispatch_attempted_at=None)
        other = NS(**{**vars(row), "pk": 2})
        patch.setattr(Refund, "objects", Rows([row, other]))
        freeze(patch, at)
        return refund, row, other

    for at, now, wanted in ((end - EDGE, end, end), (end, end, end), (end + EDGE, end, end + EDGE)):
        refund, row, other = stored(at, now)

        def pick(_result, row=row, other=other):
            return row.dispatch_attempted_at, other.dispatch_attempted_at

        yield (refund, None, now, "why"), {}, (wanted, None), pick


def failed_step_report(case, patch):
    """A failed refund step is reported once per space and payment, then not again for seven days."""
    from apps.core import lock_order
    from apps.payments import notifications_l5, refund_step_notice as notice
    from apps.payments.models import Payment
    end, week = case.bounds[1], timedelta(days=7)
    sent = []
    payment = NS(pk=7, makerspace_id=123, makerspace="own")
    no_transactions(patch)
    patch.setattr(Payment, "objects", Rows([payment]))
    patch.setattr(lock_order, "lock_audited_rows", lambda rows, **kwargs: rows)
    patch.setattr(notice.audit, "record", lambda *a, **k: NS(pk=5))
    patch.setattr(notifications_l5, "notify_refund_needs_check", lambda payment, pk: sent.append(pk))

    def pick(_result):
        got = list(sent)
        sent.clear()
        return got

    freeze(patch, end)
    for created, space, wanted in ((end - week - EDGE, 123, [5]), (end - week, 123, [5]),
                                   (end - week + EDGE, 123, []), (end - week + EDGE, 999, [5])):
        patch.setattr(notice.AuditLog, "objects", Rows([NS(
            makerspace_id=space, action="payment.refund_step_failed", target_type="payments.payment",
            target_id="7", created_at=created)]))
        yield (7,), {"failed_step": True}, wanted, pick


def held_back_reminder(case, patch):
    """A step that cannot go out is offered again fifteen minutes later, to the microsecond."""
    from apps.payments import checkout_coordination, checkout_subject, reminders
    released = []
    patch.setattr(reminders, "_payments", lambda space: Rows([NS(pk=8)]))
    patch.setattr(checkout_subject, "subject_is_cancelled", lambda payment: False)
    patch.setattr(checkout_coordination, "settlement_in_progress", lambda payment: True)
    patch.setattr(reminders, "release_claim", lambda **kwargs: released.append(kwargs["retry_at"]))

    def pick(_result):
        got = list(released)
        released.clear()
        return got

    space = case.space()
    for now in _around(case):
        yield (space, NS(subject="8"), now), {}, [now + timedelta(minutes=15)], pick
    yield (space, NS(subject="donation"), case.bounds[1]), {}, [], pick


def released_case(case, patch):
    """Only a due added after the case was released is split off into the case that stays open."""
    from apps.payments import services_refund_cases as service
    end = case.bounds[1]
    dues = [NS(pk=1, created_at=end - EDGE), NS(pk=2, created_at=end), NS(pk=3, created_at=end + EDGE)]
    patch.setattr(service, "_added_since_release", lambda row, refund: 30)
    patch.setattr(service, "refundable_balance", lambda payment: 100)
    patch.setattr(service, "round_down", lambda amount, currency: amount)
    patch.setattr(service, "case_dues", lambda row: dues)
    patch.setattr(service, "record_case", lambda *a, **k: None)
    opened = []
    patch.setattr(service, "_open_rest", lambda row, owed, places, refund_id, **k: opened.append(places["due_ids"]))
    row = NS(pk=1, payment=NS(currency="usd"), policy_snapshot={}, due_amount=80, refund_id=None,
             released=({"shares": 0}, end), save=lambda **kwargs: None)

    def pick(_result):
        return opened[-1], row.policy_snapshot["moved_due_ids"], row.due_amount

    yield ([row], NS(pk=9)), {"actor": None}, ([3], [3], 50), pick


def lost_credentials(case, patch):
    """One notice per space in seven days; another space's notice does not silence this one."""
    from apps.payments import notifications_l5, terminal_rail_poll as poll
    from apps.payments.models import Payment
    end, week = case.bounds[1], timedelta(days=7)
    sent = []
    payment = NS(pk=7, makerspace_id=123, makerspace="own")
    patch.setattr(Payment, "objects", Rows([payment]))
    patch.setattr(poll, "transaction", ATOMIC)
    patch.setattr(poll, "native_order", lambda payment: False)
    patch.setattr(poll, "closed_by_time", lambda *a: False)
    patch.setattr(poll, "lock_audited_rows", lambda rows, **kwargs: rows)
    patch.setattr(poll, "unverifiable_pages", lambda space, opened_at: [payment])
    patch.setattr(poll.audit, "record", lambda *a, **k: NS(pk=5))
    patch.setattr(notifications_l5, "notify_checkout_unverifiable", lambda payment, pk: sent.append(pk))

    def pick(_result):
        got = list(sent)
        sent.clear()
        return got

    freeze(patch, end)
    for created, space, wanted in ((end - week - EDGE, 123, [5]), (end - week, 123, [5]),
                                   (end - week + EDGE, 123, []), (end - week + EDGE, 999, [5])):
        patch.setattr(poll.AuditLog, "objects", Rows([NS(
            makerspace_id=space, action="payment.checkout_unverifiable", created_at=created)]))
        yield (payment, lambda row: None), {}, wanted, pick


def open_pages(case, patch):
    """Every open page is judged by one instant, the instant of this sweep."""
    from apps.payments import resolution, terminal_rail_poll as poll
    from apps.payments.models import Payment
    row = NS(pk=1)
    seen = []
    patch.setattr(poll, "settled_attempts", lambda spaces: Rows([row]))

    class Pending:
        def filter(self, *args, **kwargs):
            assert not kwargs or kwargs["makerspace_id"] == 123, kwargs
            return self

        def exclude(self, **kwargs):
            return self

        def select_related(self, *names):
            return Rows([])

    patch.setattr(Payment, "objects", Pending())
    patch.setattr(poll, "native_order", lambda payment: False)
    patch.setattr(poll, "closed_by_time", lambda payment, opened, now=None: bool(seen.append(now)))
    patch.setattr(resolution, "source_for_payment", lambda payment: None)

    def pick(result):
        got = list(seen)
        seen.clear()
        return result, got

    for at in _around(case):
        freeze(patch, at)
        yield (123, lambda payment: None), {}, ([row], [at]), pick


CASES = register((
    ("payments.checkout_subject", "require_recordable_subject", debit_receipt),
    ("payments.debits", "record_started", debit_started),
    ("payments.donations.tasks", "_due_perks", due_perks),
    ("payments.event_payouts.payee_workflow", "delete", payee_delete),
    ("payments.event_payouts.queries", "allowed_actions", owner_actions),
    ("payments.refund_dispatch_lookup", "_back_off", back_off),
    ("payments.refund_step_notice", "_tell", failed_step_report),
    ("payments.reminders", "_release_if_waiting", held_back_reminder),
    ("payments.services_refund_cases", "approve_released_cases", released_case),
    ("payments.terminal_rail_poll", "report_unverifiable", lost_credentials),
    ("payments.terminal_rail_poll", "unverifiable_pages", open_pages),
))
