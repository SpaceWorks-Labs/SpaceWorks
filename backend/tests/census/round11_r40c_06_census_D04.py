"""D04 round 40C shard 06 (lending): staff reminders, deadline notices, waitlist offers and closing with an issue.

The limit is the New York midnight ending the scenario day, or one day before it.
"""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.round11_r40c_01_census_D04 import probes
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
ZONE = ZoneInfo("America/New_York")


def _k(module, name):
    return key("hardware_requests." + module, name)


def manual_send(invoke, case, patch):
    from apps.audit import services as audit
    from apps.hardware_requests import manual_reminders
    from apps.hardware_requests.models import HardwareRequest
    from tests.return_helpers import make_issued_request, make_product
    end = case.bounds[1]
    # A reminder that was queued a day before `end` blocks until 24 elapsed hours have passed.
    for at, blocked in zip(probes(case), (True, True, False), strict=True):
        world = mk_world(case)
        loan = make_issued_request(world.space, world.actor, [(make_product(world.space), 1)])
        loan.return_due_at = end - 2 * DAY
        loan.requester_contact_email = loan.requester.email  # somewhere the reminder can be received
        loan.save(update_fields=["return_due_at", "requester_contact_email"])
        freeze_module(patch, audit, end - DAY)  # audit rows are stamped with datetime.now(UTC)
        audit.record(world.actor, manual_reminders.ACTION, makerspace=world.space, target=loan,
                     meta={"queued": True})
        freeze_module(patch, audit, at)
        freeze(patch, at)
        rows = HardwareRequest.objects.all()
        if blocked:
            with pytest.raises(manual_reminders.ReminderTooSoon):
                invoke(world.actor, world.space, rows, [loan.pk])
        else:
            answer = invoke(world.actor, world.space, rows, [loan.pk])
            assert sorted(answer["sent"] + answer["waiting"] + answer["not_sent"]) == [loan.pk], (case.name, at)


def due_notice(invoke, case, patch):
    from apps.hardware_requests import notification_outcomes as outcomes
    from apps.hardware_requests.models import HardwareRequest
    end = case.bounds[1]
    row = NS(return_due_at=end)
    spaces = []

    class Rows:
        def filter(self, **given):
            return self

        def first(self):
            return row

        def exists(self):
            return False

    def scoped(queryset, *, makerspace_id, **_more):
        spaces.append(makerspace_id)
        return Rows()

    patch.setattr(outcomes.rbac, "can", lambda *a: True)
    patch.setattr(outcomes.rbac, "scope_notification_policy", scoped)
    for stored, current in zip(probes(case), (False, True, False), strict=True):
        receipt = NS(action="request.return_due_updated", target_type=HardwareRequest._meta.label_lower,
                     target_id="5", actor="actor", makerspace_id=123, pk=1,
                     meta={"return_due_at": stored.isoformat()})
        assert invoke(receipt, "return_due_changed") is (row if current else None), (case.name, stored)
    assert set(spaces) == {123}


def eligible_offer(invoke, case, patch):
    from apps.hardware_requests import notifications_loans as loans
    from apps.hardware_requests.models_loans import LoanWaitlistEntry
    end = case.bounds[1]
    entry = NS(status=LoanWaitlistEntry.Status.OFFERED, offer_expires_at=end, user_id=7)
    spaces = []

    def scoped(queryset, *, makerspace_id, **_more):
        spaces.append(makerspace_id)
        return NS(filter=lambda **given: NS(first=lambda: entry))

    patch.setattr(loans.rbac, "scope_notification_policy", scoped)
    patch.setattr(loans, "_entry_revision", lambda row: "r1")
    envelope = NS(makerspace_id=123, source_id=4, audience="requester", recipient_id=7, revision="r1")
    for at, open_ in zip(probes(case), (True, False, False), strict=True):
        freeze(patch, at)
        assert invoke(envelope) is open_, (case.name, at)
    assert set(spaces) == {123}


def _sent_copies(patch):
    from apps.hardware_requests import notifications_loans as loans
    sent = []
    # The adapter runs inside a transaction; nothing here reads or writes a row.
    patch.setattr("apps.hardware_requests.notifications_p2.transaction", NS(atomic=nullcontext))
    patch.setattr(loans, "local_link", lambda space, kind: "/member")
    patch.setattr(loans, "fanout", lambda **given: sent.append(given))
    patch.setattr(loans, "_renewal_revision", lambda row: "r1")
    patch.setattr(loans, "_entry_revision", lambda row: "r1")
    return sent


def _wall(instant):
    return instant.astimezone(ZONE).strftime("%Y-%m-%d %H:%M %Z")


def renewed_due(invoke, case, patch):
    sent = _sent_copies(patch)
    space = case.space()
    space.name = "Shed"
    for at in probes(case):
        row = NS(pk=5, makerspace=space, return_due_at=at, anonymous_idempotency_key_fingerprint="",
                 requester="borrower")
        sent.clear()
        invoke(row, by_staff=False)
        assert _wall(at) in sent[0]["own"]()["text"], (case.name, at)
        assert _wall(at) in sent[0]["staff"]()["text"], (case.name, at)
        assert sent[0]["context"]["due_at"] == at.isoformat()


def offer_until(invoke, case, patch):
    sent = _sent_copies(patch)
    space = case.space()
    space.name = "Shed"
    for at in probes(case):
        entry = NS(pk=4, makerspace=space, offer_expires_at=at, product=NS(name="Drill"), user="borrower")
        sent.clear()
        invoke(entry)
        assert f"held for you until {_wall(at)}." in sent[0]["own"]()["text"], (case.name, at)


def claim_offer(invoke, case, patch):
    from rest_framework.exceptions import ValidationError
    from apps.hardware_requests import waitlist
    from apps.hardware_requests.models_loans import LoanWaitlistEntry
    from tests.return_helpers import make_product
    patch.setattr(waitlist, "feature_enabled", lambda space, feature: True)
    end = case.bounds[1]
    world = mk_world(case)
    product = make_product(world.space)
    entry = fill(LoanWaitlistEntry, {}, makerspace=world.space, user=world.member, product=product,
                 status=LoanWaitlistEntry.Status.OFFERED, offer_expires_at=end, quantity=1, held_quantity=1)
    items = [{"product": product, "quantity": 1}]
    for at, open_ in zip(probes(case), (True, False, False), strict=True):
        freeze(patch, at)
        if open_:
            assert invoke(entry.pk, world.space, world.member, items).pk == entry.pk
        else:
            with pytest.raises(ValidationError):
                invoke(entry.pk, world.space, world.member, items)
        with pytest.raises(ValidationError):
            invoke(entry.pk, world.stranger.space, world.member, items)


def close_with_issue(invoke, case, patch):
    from apps.hardware_requests import workflow
    patch.setattr(workflow, "audit", NS(record=lambda *a, **k: None))
    end = case.bounds[1]
    for at in probes(case):
        freeze(patch, at)
        for handed_over, stored in ((None, at), (end - DAY - EDGE, end - DAY - EDGE)):
            saved = []
            request = NS(status=workflow.HardwareRequest.Status.RETURNED, closed_at=handed_over,
                         makerspace=case.space(), save=lambda update_fields: saved.append(update_fields))
            invoke(request, "actor", problem_report_id=1)
            assert request.closed_at == stored and "closed_at" in saved[0], (case.name, at)


def _case(module, name, exercise, owner=None):
    """A closure (``owner.inner``) is driven through the function that builds it."""
    return _k(module, name), callable_case(_k(module, owner or name), exercise)


CASES = dict([
    _case("notification_outcomes", "current_subject", due_notice),
    _case("notifications_loans", "eligible_waitlist", eligible_offer),
    _case("notifications_loans", "notify_renewed.due", renewed_due, owner="notify_renewed"),
    _case("notifications_loans", "notify_waitlist_offer.own", offer_until, owner="notify_waitlist_offer"),
    _case("workflow", "close_returned_with_issue", close_with_issue),
])
_DATABASE = dict([
    _case("manual_reminders", "send_manual_reminders", manual_send),
    _case("waitlist", "claim", claim_offer),
])
CASES.update(_DATABASE)
DATABASE_CASES = set(_DATABASE)
