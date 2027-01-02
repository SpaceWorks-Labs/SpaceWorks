"""Round 22B shard 06 (decisions 627, 760): event-reimbursement windows, the real function on stand-in rows.

The scenario's New York day ``[start, end)`` is the event's local day; every comparison is probed one microsecond either side.

* ``claim_policy.validate_line``     an expense may not be dated after the event's LOCAL today (tomorrow opens at the local midnight);
                                     lodging nights must be date arithmetic and touch the event's local dates (never the UTC dates)
* ``projections.member_actions``     ``submit_request`` while ``request_opens_at <= now < request_closes_at``; ``create_claim`` once the
                                     event has ended (``ends_at <= now``) and strictly before the claim due instant
* ``request_workflow.subject_locked``  an offered applicant may still submit strictly before ``rsvp_due_at``
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22b_world_census_D04 import freeze
from tests.census.round11_r20_world_census_D04 import probes
from tests.census.scenarios_census_D04 import EDGE, key

ONE = timedelta(days=1)


def _code(call):
    from apps.payments.event_payouts.errors import PayoutError
    try:
        call()
    except PayoutError as refused:
        return refused.detail["code"]
    return "ok"


def _line(day, **given):
    values = {"category": "rail", "expense_date": day, "rate_date": day, "fx_rate": "1", "original_currency": "usd",
              "route": {"origin": "A", "destination": "B", "mode": "rail"}}
    values.update(given)
    return values


def validate_line(invoke, case, patch):
    start, end = case.bounds
    event = NS(timezone_name="America/New_York", starts_at=start, ends_at=end - EDGE)
    award = NS(calculation_snapshot={}, currency="usd")
    tomorrow = case.date + ONE
    for now, want in ((end - EDGE, "invalid_expense_date"), (end, "ok"), (end + EDGE, "ok")):
        freeze(patch, now)
        assert _code(lambda: invoke(_line(tomorrow), event=event, award=award)) == want, (case.name, now)
    freeze(patch, end - EDGE)
    assert _code(lambda: invoke(_line(case.date), event=event, award=award)) == "ok", "today (local) is the last allowed date"
    assert _code(lambda: invoke(_line(case.date, rate_date=case.date - ONE), event=event, award=award)) == "invalid_expense_date"
    stay = {"category": "lodging", "route": {}, "lodging_nights": 1}
    cases = (
        ((case.date, case.date + ONE), "ok"),                      # starts on the event's last local date
        ((case.date + ONE, case.date + 2 * ONE), "invalid_lodging_dates"),  # starts the day AFTER the local end
        ((case.date - ONE, case.date), "ok"),                      # ends on the event's first local date
        ((case.date - 2 * ONE, case.date - ONE), "invalid_lodging_dates"),  # ends the day BEFORE the local start
    )
    for (first, last), want in cases:
        line = _line(case.date, **stay, lodging_starts_on=first, lodging_ends_on=last)
        assert _code(lambda: invoke(line, event=event, award=award)) == want, (case.name, first, last)
    wrong = _line(case.date, **stay, lodging_starts_on=case.date, lodging_ends_on=case.date + 2 * ONE)
    assert _code(lambda: invoke(wrong, event=event, award=award)) == "invalid_lodging_dates", "nights must equal the date difference"


def member_actions(invoke, case, patch):
    from apps.event_reimbursements import attendance
    patch.setattr(attendance, "participating", lambda request: True)
    start, end = probes(case)[:2]
    for at, opens in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        freeze(patch, at)
        programme = NS(request_phase="both", request_opens_at=end, request_closes_at=None, claim_due_at=None)
        event = NS(ends_at=end + 9 * ONE, status="published")
        assert ("submit_request" in invoke(event, programme, None, None, None, True)) is opens, (case.name, at, "opens")
    for at, open_ in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        programme = NS(request_phase="both", request_opens_at=None, request_closes_at=end, claim_due_at=None)
        event = NS(ends_at=end + 9 * ONE, status="published")
        assert ("submit_request" in invoke(event, programme, None, None, None, True)) is open_, (case.name, at, "closes")
    award = NS(calculation_snapshot={}, state="accepted", reason_code="", request=None, claim_due_at=None)
    for at, ended in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        freeze(patch, at)
        programme = NS(request_phase="both", request_opens_at=None, request_closes_at=None, claim_due_at=end + 9 * ONE)
        assert ("create_claim" in invoke(NS(ends_at=end, status="published"), programme, None, award, None, True)) is ended, (case.name, at)
    for at, before_due in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        programme = NS(request_phase="both", request_opens_at=None, request_closes_at=None, claim_due_at=end)
        event = NS(ends_at=start, status="published")
        assert ("create_claim" in invoke(event, programme, None, award, None, True)) is before_due, (case.name, at, "due")


def subject_locked(invoke, case, patch):
    end = case.bounds[1]
    event, actor = NS(pk=1), NS(pk=2)
    for at, want in ((end - EDGE, "ok"), (end, "participation_not_accepted"), (end + EDGE, "participation_not_accepted")):
        freeze(patch, at)
        application = NS(event_id=1, member_id=2, registration_id=None, state="offered", rsvp_due_at=end)
        assert _code(lambda: invoke(event=event, actor=actor, application=application, phase="after_acceptance")) == want, (case.name, at)
    kept = NS(event_id=1, member_id=2, registration_id=None, state="confirmed", rsvp_due_at=None)
    freeze(patch, end + 9 * ONE)
    assert _code(lambda: invoke(event=event, actor=actor, application=kept, phase="after_acceptance")) == "ok"
    undated = NS(event_id=1, member_id=2, registration_id=None, state="offered", rsvp_due_at=None)
    assert _code(lambda: invoke(event=event, actor=actor, application=undated, phase="after_acceptance")) == "participation_not_accepted"


def _case(module, name, exercise):
    operation = key("event_reimbursements." + module, name)
    return operation, callable_case(operation, exercise)


CASES = dict([
    _case("claim_policy", "validate_line", validate_line),
    _case("projections", "member_actions", member_actions),
    _case("request_workflow", "subject_locked", subject_locked),
])
