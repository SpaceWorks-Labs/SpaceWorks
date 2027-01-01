"""Refund retry limits around elapsed leases and provider idempotency expiry."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def approved_refund(case, patch, *, last_attempt, created, suffix):
    from apps.payments.models import Refund
    from tests.payments.test_refunds import paid_deposit, stripe_space

    space, actor = stripe_space(f"d04-refund-{case.name}-{suffix}", patch, [])
    payment = paid_deposit(space, actor, intent=f"pi_d04_{case.name}_{suffix}")
    row = Refund.objects.create(payment=payment, amount=Decimal("1.00"), currency=payment.currency,
                                provider="stripe", dispatch_requested=True, created_by=actor)
    Refund.objects.filter(pk=row.pk).update(dispatch_attempted_at=last_attempt, created_at=created)
    row.refresh_from_db()
    return row, space, actor


def recovery_scan(invoke, case, patch):
    from apps.payments import refund_dispatch_recovery as module

    end = case.bounds[1]
    row, space, _ = approved_refund(case, patch, last_attempt=end - timedelta(minutes=5),
                                    created=end - timedelta(hours=1), suffix="scan")
    dispatch = Mock()
    patch.setattr(module, "dispatch_refund", dispatch)
    for at, expected in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        dispatch.reset_mock()
        assert invoke(at, makerspace_id=space.pk) is None
        if expected:
            dispatch.assert_called_once_with(row, actor=None, now=at)
        else:
            dispatch.assert_not_called()


def recovery_batch(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.payments import services_refunds
    from apps.payments.models import Refund
    from apps.payments_rail import provider_poll

    end = case.bounds[1]
    row, space, _ = approved_refund(case, patch, last_attempt=end - timedelta(hours=1),
                                    created=end - timedelta(hours=23), suffix="batch")
    # The window is judged inside dispatch_refund now, so the stand-ins sit at the provider calls below it.
    send = Mock(return_value=None)
    patch.setattr(services_refunds, "_send_to_provider", send)
    patch.setattr(provider_poll, "find_refund", Mock(return_value=None))
    candidates = Refund.objects.filter(pk=row.pk)
    for at, expired in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        send.reset_mock()
        invoke(candidates, at)
        if expired:
            send.assert_not_called()
        else:
            send.assert_called_once_with(row, at)
        logs = AuditLog.objects.filter(makerspace=space, action="payment.refund_dispatch_blocked",
                                      meta__refund_id=row.pk, meta__reason="provider_key_window_elapsed")
        assert logs.count() == int(expired)


def dispatch(invoke, case, patch):
    from apps.payments import services_refunds as module
    from apps.payments_rail import provider_poll

    end = case.bounds[1]
    sender = Mock(return_value=None)
    lookup = Mock(return_value=None)
    patch.setattr(module, "_send_to_provider", sender)
    patch.setattr(provider_poll, "find_refund", lookup)
    for window, last_attempt, created in (
        ("lease", end - timedelta(minutes=5), end - timedelta(hours=1)),
        ("retention", end - timedelta(minutes=10), end - timedelta(hours=23)),
    ):
        row, _, actor = approved_refund(case, patch, last_attempt=last_attempt, created=created, suffix=window)
        # (looked up at the provider, sent again): a passed lease always asks first, and nothing is sent
        # once the provider's key has expired.
        expected = ((False, False), (True, True), (True, True)) if window == "lease" else (
            (True, True), (True, False), (True, False))
        for at, (looked_up, eligible) in zip((end - EDGE, end, end + EDGE), expected, strict=True):
            type(row).objects.filter(pk=row.pk).update(dispatch_attempted_at=last_attempt, last_sent_at=None, not_found_at=None)
            row.refresh_from_db()
            freeze(patch, at)
            sender.reset_mock()
            lookup.reset_mock()
            assert invoke(row, actor=actor, now=at) == (row, False)
            assert (lookup.call_count, sender.call_count) == (int(looked_up), int(eligible)), (case.name, window, at)
            if eligible:
                sender.assert_called_once_with(row, at)
            row.refresh_from_db()
            stamped = at if looked_up and not eligible else last_attempt  # a closed window backs off instead
            assert (row.dispatch_attempted_at, row.status) == (stamped, "pending")


def dispatch_after_lookup(invoke, case, patch):
    from apps.payments import services_refunds as module

    end = case.bounds[1]
    provider = Mock()
    patch.setattr(module, "get_provider", lambda name: provider)
    for index, at in enumerate((end - EDGE, end, end + EDGE)):
        row, _, _ = approved_refund(case, patch, last_attempt=end - timedelta(hours=1),
                                    created=end - timedelta(hours=23), suffix=f"send-{index}")
        freeze(patch, at)
        provider.reset_mock()
        result = invoke(row, end - 2 * EDGE)
        row.refresh_from_db()
        if at < end:
            assert result == (provider.create_refund.return_value, False)
            request = provider.create_refund.call_args.args[1]
            assert (request.amount_minor, request.idempotency_key) == (100, f"payment-refund-{row.pk}")
            assert row.dispatch_attempted_at == at
        else:
            assert result is None
            provider.create_refund.assert_not_called()
            assert row.dispatch_attempted_at == end - timedelta(hours=1)


def recovery_task(invoke, case, patch):
    from apps.payments import refund_case_sweeper, refund_dispatch_recovery

    calls = []
    result = {"cases": 2}
    patch.setattr(refund_dispatch_recovery, "resume_refund_dispatches", lambda: calls.append("dispatches"))
    patch.setattr(refund_case_sweeper, "rebuild_missed_refund_cases", lambda: calls.append("cases") or result)
    freeze(patch, case.now)
    assert invoke() is result
    assert calls == ["dispatches", "cases"]


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("payments.refund_dispatch_recovery", "resume_refund_dispatches", recovery_scan),
        ("payments.refund_dispatch_recovery", "_recover_batch", recovery_batch),
        ("payments.services_refunds", "dispatch_refund", dispatch),
        ("payments.services_refunds", "_send_to_provider", dispatch_after_lookup),
        ("payments.tasks", "rebuild_refund_cases_task", recovery_task),
    )
}
DATABASE_CASES = set(CASES)


# The registry no longer counts this function; its proof is kept and still runs
# (test_moved_time_rules_de_census_D04).
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/payments/refund_dispatch_recovery.py::_recover_batch",  # the window is judged in refund_dispatch_lookup
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
