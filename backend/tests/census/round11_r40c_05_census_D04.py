"""D04 round 40C shard 05 (lending): contact codes, hand-out due times, guest passes, the overdue block, reminders
and lost tools.

The limit is the New York midnight ending the scenario day, or the stated span before it.
"""
from contextlib import nullcontext
from datetime import datetime, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.round11_r40c_01_census_D04 import probes
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
ZONE = ZoneInfo("America/New_York")


def _k(module, name):
    return key("hardware_requests." + module, name)


def _code(space, email, **stamps):
    from apps.accounts.models import EmailVerificationChallenge
    from apps.accounts.services_registration import _digest
    from apps.hardware_requests.contact_verification import email_key
    from apps.makerspaces.anonymous_requesters import get_or_create_anonymous_requester
    return EmailVerificationChallenge.objects.create(
        user=get_or_create_anonymous_requester(space), email=email_key(space, email),
        code_digest=_digest("123456"), **stamps)


def consume(invoke, case, patch):
    from rest_framework.exceptions import ValidationError
    end = case.bounds[1]
    for at, live in zip(probes(case), (True, False, False), strict=True):
        world = mk_world(case)
        own = _code(world.space, "a@example.test", expires_at=end)
        other = _code(world.stranger.space, "a@example.test", expires_at=end)
        freeze(patch, at)
        if live:
            assert invoke(world.space, "a@example.test", "123456").pk == own.pk
        else:
            with pytest.raises(ValidationError):
                invoke(world.space, "a@example.test", "123456")
        own.refresh_from_db()
        other.refresh_from_db()
        assert own.consumed_at == (at if live else None), (case.name, at)
        assert other.consumed_at is None


def spend(invoke, case, patch):
    from rest_framework.exceptions import ValidationError
    end = case.bounds[1]
    for at, live in zip(probes(case), (True, False, False), strict=True):
        world = mk_world(case)
        own = _code(world.space, "a@example.test", expires_at=end)
        other = _code(world.stranger.space, "a@example.test", expires_at=end)
        freeze(patch, at)
        if live:
            invoke(own.pk)
        else:
            with pytest.raises(ValidationError):
                invoke(own.pk)
        own.refresh_from_db()
        other.refresh_from_db()
        assert own.consumed_at == (at if live else None), (case.name, at)
        assert other.consumed_at is None


def spent_matches(invoke, case, patch):
    end = case.bounds[1]
    world = mk_world(case)
    spent_at = end - DAY
    _code(world.space, "a@example.test", expires_at=end, consumed_at=spent_at)
    for at, live in zip(probes(case), (True, False, False), strict=True):
        freeze(patch, at)
        assert invoke(world.space, "a@example.test", "123456", spent_at=spent_at) is live, (case.name, at)
        assert invoke(world.stranger.space, "a@example.test", "123456", spent_at=spent_at) is False


def handout_due(invoke, case, patch):
    from apps.hardware_requests.workflow_errors import RequestValidationError
    patch.setattr("apps.hardware_requests.guest_lending.cap_due",
                  lambda space, borrower, due, staff_entered=False, **_more: due)
    space = case.space()
    for at in probes(case):
        freeze(patch, at)
        wall = at.astimezone(ZONE)
        # 365 calendar days keeping the New York wall time, worked out here without the app's helper.
        latest = datetime.combine(wall.date() + timedelta(days=365), wall.time(), tzinfo=ZONE)
        for due, code in ((at - EDGE, "due_in_past"), (at, "due_in_past"), (latest + EDGE, "due_too_late")):
            with pytest.raises(RequestValidationError) as refused:
                invoke(space, "borrower", [], due)
            assert refused.value.code == code, (case.name, at, due)
        for due in (at + EDGE, latest - EDGE, latest):
            assert invoke(space, "borrower", [], due) == due, (case.name, at, due)


def guest_rows(invoke, case, patch):
    from apps.makerspaces.models import GuestPass
    patch.setattr("apps.hardware_requests.direct_loan_guests.guest_passes_on", lambda space: True)
    end = case.bounds[1]
    world = mk_world(case)

    def holder(space, valid_from, valid_until):
        from apps.accounts.models import User
        name = "guest-" + uuid4().hex[:12]
        user = User.objects.create_user(username=name, email=name + "@example.test")
        fill(GuestPass, {}, makerspace=space, holder=user, kind="sponsored", status="active",
             valid_from=valid_from, valid_until=valid_until, pass_date=case.date, entitlements={})
        return user.pk

    ending = holder(world.space, end - DAY, end)
    starting = holder(world.space, end, end + DAY)
    holder(world.stranger.space, end - DAY, end + DAY)
    for at, expected in zip(probes(case), ([ending], [starting], [starting]), strict=True):
        freeze(patch, at)
        assert [row.user.pk for row in invoke(world.space)] == expected, (case.name, at)


def overdue_block(invoke, case, patch):
    from apps.hardware_requests.loan_eligibility import OverdueLoanBlock
    from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
    end = case.bounds[1]
    world = mk_world(case)
    due = end - timedelta(days=14)  # fourteen elapsed days, so a shifted clock hour does not move the limit
    for space in (world.space, world.stranger.space):
        MakerspaceLoanPolicy.objects.create(makerspace=space, block_new_loans_after_overdue_days=14)
    for tool in (False, True):
        borrower = fill(HardwareRequest, {}, makerspace=world.stranger.space, status="issued",
                        return_due_at=due - DAY).requester
        if tool:
            fill(PublicToolLoan, {Makerspace: world.space}, makerspace=world.space, requester=borrower,
                 status=PublicToolLoan.Status.CHECKED_OUT, due_at=due)
        else:
            fill(HardwareRequest, {}, makerspace=world.space, requester=borrower, status="issued", return_due_at=due)
        for at, blocked in zip(probes(case), (False, True, True), strict=True):
            freeze(patch, at)
            if blocked:
                with pytest.raises(OverdueLoanBlock):
                    invoke(borrower, world.space)
            else:  # the older overdue loan in the other space does not count here
                assert invoke(borrower, world.space) is None, (case.name, at, tool)


class _Rows:
    def __init__(self, row):
        self.row = row

    def select_related(self, *names):
        return self

    def filter(self, **given):
        return self

    def first(self):
        return self.row


def current_reminder(invoke, case, patch):
    from apps.hardware_requests import loan_reminders
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
    end = case.bounds[1]
    due = end - timedelta(hours=72)  # the later step falls due at `end`
    loan = NS(pk=5, return_due_at=due, return_reminder_sent_at=None)
    policy = NS(loan_reminder_offsets_hours=[0, 72], loan_escalate_overdue_days=0)
    asked = []

    def rows(model, space):
        asked.append(space)
        return _Rows(policy if model is MakerspaceLoanPolicy else loan)

    patch.setattr(loan_reminders, "_rows", rows)
    space = case.space()
    reminder = NS(offset_seconds=0, kind="borrower", subject=f"5:{due.isoformat()}", due_at=due)
    for at, sent in zip(probes(case), (True, False, False), strict=True):
        assert invoke(space, reminder, at) is (loan if sent else None), (case.name, at)
        assert invoke(space, reminder) is loan  # no clock given: nothing is superseded
    assert set(map(id, asked)) == {id(space)}


def reminder_line(invoke, case, patch):
    end = case.bounds[1]
    items = [NS(product=NS(name="Drill")), NS(product=NS(name="Saw"))]
    loan = NS(pk=5, return_due_at=end,
              items=NS(select_related=lambda *a: NS(order_by=lambda *a: items)))
    for at, overdue in zip(probes(case), (False, False, True), strict=True):
        line = invoke(loan, at, ZONE)
        assert line.startswith("Request #5 (Drill, Saw) is "), line
        assert ("is overdue" in line) is overdue, (case.name, at, line)


def declare_lost(invoke, case, patch):
    from apps.hardware_requests import lost_workflow as lost
    from apps.inventory.models import TrackingMode
    seen = []
    locked = NS(makerspace_id=123, makerspace=case.space(), pk=5, issue_evidence_id=9)
    item = NS(pk=1, product_id=2, product=NS(tracking_mode=TrackingMode.INDIVIDUAL))
    patch.setattr(lost, "transaction", NS(atomic=nullcontext))
    for name, stub in (
            ("lock_makerspace", lambda *a, **k: None), ("locked_request", lambda request: locked),
            ("_require_returnable", lambda row: None), ("_refuse_tool_loan", lambda row: None),
            ("_outstanding_lines", lambda row, ids: [(item, 1)]), ("product_stock", lambda *a, **k: {}),
            ("availability", NS(return_items=lambda row, lines: None)),
            ("_mark_units_lost", lambda actor, row, line, now: seen.append((line.pk, now))),
            ("_write_lost_row", lambda *a: None), ("finalize_return_status", lambda row, actor: "request.closed"),
            ("audit", NS(record=lambda *a, **k: None)), ("stock_changes", lambda *a: {})):
        patch.setattr(lost, name, stub)
    for at in probes(case):
        freeze(patch, at)
        seen.clear()
        assert invoke("actor", NS(makerspace_id=123), reason=next(iter(lost.LOST_REASONS)), remark="gone") is locked
        assert seen == [(1, at)], case.name


def _case(module, name, exercise):
    return _k(module, name), callable_case(_k(module, name), exercise)


CASES = dict([
    _case("direct_loan_due", "handout_due", handout_due),
    _case("loan_reminders", "_current", current_reminder),
    _case("loan_reminders", "reminder_line", reminder_line),
    _case("lost_workflow", "declare_lost", declare_lost),
])
_DATABASE = dict([
    _case("contact_verification", "consume_code", consume),
    _case("contact_verification", "spend_code", spend),
    _case("contact_verification", "spent_code_matches", spent_matches),
    _case("direct_loan_guests", "guest_pass_rows", guest_rows),
    _case("loan_eligibility", "require_no_overdue_block", overdue_block),
])
CASES.update(_DATABASE)
DATABASE_CASES = set(_DATABASE)
