"""Lot B of the D04 missing register, shard 04: membership terms, admission promises and renewal reminders."""
from datetime import UTC, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.round11_r40a_00_census_D04 import (
    EDGE, STEPS, ZERO, Rows, case_of, freeze, no_db, nothing, row, table,
)

DAY = timedelta(days=1)
NEW_YORK = ZoneInfo("America/New_York")


def kept_for_payer(invoke, case, patch):
    from apps.makerspaces import membership_admission_closing as module, membership_plan_promise
    from apps.payments import checkout_coordination, debits
    patch.setattr(debits, "pending", lambda payment: False)
    patch.setattr(checkout_coordination, "settlement_in_progress", lambda payment: False)
    payment = NS(status=module.Payment.Status.PENDING)
    for step, kept in zip(STEPS, (True, False, False)):
        end = case.now - module.LATE_NEWS - step
        patch.setattr(membership_plan_promise, "payable_until", lambda *a: end)
        assert invoke(row(1, expires_at=end - DAY), payment, case.now) is kept, (case.name, step)
    for step, lengthened in zip(STEPS, (False, False, True)):
        end = case.now + step
        patch.setattr(membership_plan_promise, "payable_until", lambda *a: end)
        held = row(1, expires_at=end - DAY)
        assert invoke(held, payment, case.now) is True
        assert (held.expires_at == end) is lengthened, (case.name, step)


def running_period(invoke, case, patch):
    from apps.makerspaces import membership_plan_types as types
    space = case.space()
    rolling = NS(plan_type=types.PlanType.ROLLING)
    start = case.now - 10 * DAY
    patch.setattr(types, "interval_end", lambda plan, at: at.astimezone(UTC) + 10 * DAY)  # elapsed days, so the step is exact
    patch.setattr(types, "term_end", lambda plan, at: None)
    # a period ending exactly now is over: the next one is the running one
    for step, rolled in zip(STEPS, (True, True, False)):
        got = invoke(rolling, space, start + step, case.now)
        assert got == start + step + (10 * DAY if rolled else ZERO), (case.name, step, got)
    # A financial-year term that ends at this instant is over: the current year starts instead of the file's date.
    from apps.makerspaces.financial_year import fy_bounds
    from apps.makerspaces.local_time import local_day_bounds
    year = NS(plan_type=types.PlanType.FINANCIAL_YEAR)
    old, this_year = case.now - 800 * DAY, local_day_bounds(space, fy_bounds(space, case.now)[0])[0]
    for step, over in zip(STEPS, (True, True, False)):
        patch.setattr(types, "term_end", lambda plan, at: case.now + step)
        assert invoke(year, space, old, case.now) == (this_year if over else old), (case.name, step)


def imported_term(invoke, case, patch):
    from apps.makerspaces import membership_plan_types as types
    space, plan = case.space(), NS(plan_type=None)
    for step, passed in zip(STEPS, (True, True, False)):
        patch.setattr(types, "term_end", lambda plan, at: case.now + step)
        starts, ends = invoke(plan, space, None, None, case.now)
        assert (ends == case.now + step) is passed and (ends is None) is not passed, (case.name, step, ends)
        if passed:
            assert starts == (ends - DAY if ends <= case.now else case.now), (case.name, step)


def year_joined(invoke, case, patch):
    space = case.space()
    for at in (case.bounds[0] - EDGE, case.bounds[0], case.bounds[1] - EDGE, case.bounds[1]):
        assert invoke(space, at) == at.astimezone(NEW_YORK).year, (case.name, at)
    assert invoke(space, None) is None


def _payment(case, created=None, due=None, status="pending"):
    return NS(makerspace=case.space(), created_at=created or case.now, due_at=due, status=status)


def _end_of(day):
    from datetime import datetime, time
    return datetime.combine(day + DAY, time.min, NEW_YORK)


def pay_deadline(invoke, case, patch):
    from datetime import timedelta
    from apps.makerspaces.membership_plan_promise import PROMISE
    assert PROMISE == timedelta(days=14)  # the length itself: a changed number fails
    from apps.makerspaces.membership_plan_promise import PROMISE
    created = case.date
    for at in (case.bounds[0], case.bounds[1] - EDGE):
        assert invoke(_payment(case, at)) == _end_of(created + PROMISE), (case.name, at)
    later = case.bounds[0] + 20 * DAY + timedelta(hours=12)
    assert invoke(_payment(case, case.now, later)) == _end_of(later.astimezone(NEW_YORK).date())
    # A due date earlier than the promise never shortens it.
    assert invoke(_payment(case, case.now, case.now + 2 * DAY)) == _end_of(case.date + PROMISE), case.name


def last_payable(invoke, case, patch):
    from datetime import timedelta
    from apps.makerspaces.membership_plan_promise import PROMISE
    assert PROMISE == timedelta(days=14)  # the length itself: a changed number fails
    from apps.makerspaces.membership_plan_promise import PROMISE
    assert invoke(_payment(case)) == _end_of(case.date + PROMISE) - timedelta(seconds=1), case.name


def promise(invoke, case, patch):
    from datetime import timedelta
    from apps.makerspaces.membership_plan_promise import PROMISE
    assert PROMISE == timedelta(days=14)  # the length itself: a changed number fails
    from apps.makerspaces.membership_plan_promise import PROMISE
    payment = _payment(case)
    limit = _end_of(case.date + PROMISE)
    held = NS(admission_payment_id=1, admission_payment=payment)
    for step, holds in zip(STEPS, (True, False, False)):
        assert invoke(held, now=limit + step) is holds, (case.name, step)


def lapsed(invoke, case, patch):
    from datetime import timedelta
    from apps.makerspaces.membership_plan_promise import PROMISE
    assert PROMISE == timedelta(days=14)  # the length itself: a changed number fails
    from apps.makerspaces import membership_plan_promise as module, models
    from apps.payments import debits
    freeze(case, patch)
    patch.setattr(module, "space_closed", lambda space: False)
    patch.setattr(debits, "pending_ids", lambda pk: [])
    space = case.space()
    table(patch, models.Makerspace, space)
    today_start = case.bounds[0]
    old = _end_of(case.date - module.PROMISE - DAY)  # the start of the day `today - PROMISE`

    def asked(pk, expires, due=None, created=old - DAY, tenant=None):
        return row(pk, makerspace_id=tenant or space.pk, state="awaiting_payment", expires_at=expires,
                   admission_payment_id=pk, selected_plan=NS(join_mode="open"),
                   admission_payment=NS(due_at=due, created_at=created))
    table(patch, models.MembershipRequest,
          *[asked(i, case.now + step) for i, step in enumerate(STEPS)],
          *[asked(10 + i, case.now, due=today_start + step) for i, step in enumerate(STEPS)],
          *[asked(20 + i, case.now, created=old + step) for i, step in enumerate(STEPS)],
          asked(9, case.now - DAY, tenant=8))
    got = [r.pk for r in invoke(space.pk)]
    assert got == [0, 1, 10, 20], (case.name, got)


def days_in_term(invoke, case, patch):
    space = case.space()
    starts = case.bounds[0]
    for wall_days, ends in ((1, case.bounds[1]), (30, None)):
        local = starts.astimezone(NEW_YORK)
        ends = ends or (local + timedelta(days=wall_days)).astimezone(local.tzinfo)
        assert invoke(space, NS(starts_at=starts, ends_at=ends)) == wall_days, (case.name, wall_days)
    assert invoke(space, NS(starts_at=starts, ends_at=None)) == 365


def reask(invoke, case, patch):
    from apps.makerspaces import membership_renewal_conditions as module
    patch.setattr(module, "renewal_ahead", lambda *a: True)
    for days, window in ((None, 14), (30, 30)):
        plan = NS(renewal_reask_answers=True, renewal_reask_photo=False, renewal_open_days=days)
        for step, asked in zip(STEPS, (True, True, False)):
            term = NS(renewal_reasked_at=None, plan=plan, ends_at=case.now + timedelta(days=window) + step)
            patch.setattr(module, "current_term", lambda membership: term)
            assert bool(invoke("membership", case.now)) is asked, (case.name, days, step)


def due_step(invoke, case, patch):
    from datetime import timedelta
    from apps.makerspaces.membership_renewal_reminders import LAPSE_TIMELY
    assert LAPSE_TIMELY == timedelta(days=30)  # the length itself: a changed number fails
    from apps.makerspaces import membership_renewal_reminders as module
    space = case.space()

    def steps(at, kind):
        patch.setattr(module, "_steps", lambda space, term: [(kind, at)])
        return invoke(space, "term", case.now)
    for step, due in zip(STEPS, (True, True, False)):
        assert (steps(case.now + step, "lapsed") is not None) is due, (case.name, step)
    for step, timely in zip(STEPS, (False, False, True)):
        assert (steps(case.now - module.LAPSE_TIMELY + step, "lapsed") is not None) is timely, (case.name, "old", step)
    # "N days ahead" speaks only on its own local day
    midnight = case.now.astimezone(NEW_YORK).replace(hour=0, minute=0, second=0, microsecond=0)
    assert steps(midnight, "day:-3") == ("day:-3", midnight)
    assert steps(midnight - EDGE, "day:-3") is None, case.name


def subject_key(invoke, case, patch):
    space = case.space()
    for at in (case.bounds[0] - EDGE, case.bounds[0], case.bounds[1] - EDGE, case.bounds[1]):
        assert invoke(space, NS(pk=3, ends_at=at)) == f"3:{at.astimezone(NEW_YORK).date().isoformat()}", (case.name, at)


def spoken_about(invoke, case, patch):
    for step, lapsed_hit, renewal_hit in zip(STEPS, (False, True, True), (False, True, False)):
        assert invoke("s", "term", "3", case.now + step, "lapsed", case.now) is lapsed_hit, (case.name, step)
        assert invoke("s", "term", "3", case.now + step, "renewal_due", case.now) is renewal_hit, (case.name, step)


def _waiting(case, patch, at, terms_left=True):
    from apps.makerspaces import membership_renewal_reminders as module
    term = row(3, membership=NS(renewal_cancelled_at=None), next_term=None, status="active")
    patch.setattr(module, "rbac", NS(scope_for_scheduled_work=lambda rows, **kw: Rows(term)))
    patch.setattr(module, "_steps", lambda space, term: [("lapsed", at)])
    patch.setattr(module, "feature_enabled", lambda *a: True)
    patch.setattr(module, "_terms", lambda space: Rows(*([term] if terms_left else [])))
    return module


def wait_until(invoke, case, patch):
    from datetime import timedelta
    from apps.makerspaces.membership_renewal_reminders import LAPSE_TIMELY, RETRY
    assert LAPSE_TIMELY == timedelta(days=30)  # the length itself: a changed number fails
    assert RETRY == timedelta(minutes=15)  # the length itself: a changed number fails
    space = NS(pk=1)
    for step, waits in zip(STEPS, (False, False, True)):
        at = case.now + step
        _waiting(case, patch, at)
        reminder = NS(subject="3", kind="lapsed", due_at=at)
        assert invoke(space, reminder, case.now) == (at if waits else None), (case.name, step)
    module = _waiting(case, patch, case.now - DAY, terms_left=False)
    for step, dead in zip(STEPS, (False, True, True)):
        due = case.now - module.LAPSE_TIMELY - step
        patch.setattr(module, "_steps", lambda space, term: [("lapsed", due)])
        got = invoke(space, NS(subject="3", kind="lapsed", due_at=due), case.now)
        assert (got is None) is dead and (dead or got == case.now + module.RETRY), (case.name, step, got)


def built(invoke, case, patch):
    from apps.makerspaces import membership_renewal_reminders as module
    seen = []
    patch.setattr(module, "_current", lambda space, reminder, now: seen.append(now))
    patch.setattr(module, "_wait_until", lambda space, reminder, now: seen.append(now) or now + DAY)
    patch.setattr(module, "release_claim", lambda **kw: seen.append(kw["retry_at"]))
    assert invoke("space", "reminder", case.now, None) is None
    assert seen == [case.now, case.now, case.now + DAY], (case.name, seen)


def discovered(invoke, case, patch):
    from apps.makerspaces import membership_renewal_reminders as module
    seen = []
    patch.setattr(module, "run_membership_renewals", lambda **kw: seen.append(kw["now"]))
    patch.setattr(module, "feature_enabled", lambda *a: True)
    term = row(3, ends_at=case.now + DAY)
    patch.setattr(module, "_terms", lambda space: Rows(term))
    patch.setattr(module, "_due_now", lambda space, term, now: seen.append(now) or ("renewal_due", now - EDGE))
    patch.setattr(module, "_schedules", lambda space: Rows())
    (found,) = list(invoke(NS(pk=1, timezone="America/New_York"), case.now, 5, None))
    assert seen == [case.now, case.now], (case.name, seen)
    assert found.due_at == case.now - EDGE


_P, _R = "makerspaces.membership_plan_promise", "makerspaces.membership_renewal_reminders"
_I = "makerspaces.membership_import_accept"
CASES = dict((
    case_of("makerspaces.membership_admission_closing", "_keep_for_payer", kept_for_payer),
    case_of(_I, "current_period_start", running_period),
    case_of(_I, "import_term", imported_term),
    case_of("makerspaces.membership_number", "joined_year", year_joined),
    case_of(_P, "deadline", pay_deadline),
    case_of(_P, "lapsed_admissions", lapsed),
    case_of(_P, "last_moment", last_payable),
    case_of(_P, "promise_holds", promise),
    case_of("makerspaces.membership_plan_types", "term_days", days_in_term),
    case_of("makerspaces.membership_renewal_conditions", "reask_pending", reask),
    case_of(_R, "_due_now", due_step),
    case_of(_R, "_key", subject_key),
    case_of(_R, "_speaks_about", spoken_about),
    case_of(_R, "_wait_until", wait_until),
    case_of(_R, "build", built),
    case_of(_R, "discover", discovered),
))
