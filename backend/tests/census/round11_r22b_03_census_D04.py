"""Round 22B shard 03 (decisions 627, 898): finance-attachment / payee retention clocks, the real function on stand-in rows.

Every instant is anchored on the scenario (the New York day END), so the five scenarios move the instants across the spring / fall
DST change, month, leap and year ends. All windows here are ELAPSED durations on absolute instants (24 h upload life, the retention
days a terminal anchor adds), never a calendar day; the function must therefore agree with exact ``timedelta`` maths.

* ``attachment_processing.complete_locked``   an upload completes only while ``now < created_at + 24 h`` (equality is expired)
* ``attachment_workflow.attach_locked``       an unattached asset attaches while ``created_at + 24 h > now`` (an attached one never expires here)
* ``attachment_workflow.hold_locked``         a hold needs a review date STRICTLY after now; a release needs none
* ``payee_workflow.close_locked``             purge_due_at = terminal anchor + exact elapsed days; a closed row is never re-anchored
* ``payee_workflow.purge_locked``             a payee purges once ``purge_due_at <= now`` (inclusive) and no retention hold
* ``portable.import_payee``                   an imported payee purges once ``purge_due_at <= now`` unless held / owed
* ``retention.expire_asset``                  abandoned = unattached and ``created + 24 h <= now``; else expired once ``expires_at <= now``
"""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace as NS

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(hours=24)
_P = "payments.event_payouts."


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def silence(patch, module, *names):
    for name in names:
        patch.setattr(module, name, lambda *a, **k: None)


def _row(**given):
    values = dict(generation=1, state="initiated", created_at=None, version=0, makerspace=None, pk=1, expired_at=None, attached_at=None,
                  binding_uuid="b", owner_member_id=7, scan_status="clean", actual_bytes=5, expected_bytes=5, canonical_mime="image/png",
                  sha256="x", legal_hold_reason_code="", legal_hold_until=None, save=lambda **k: None)
    values.update(given)
    return NS(**values)


def _outcome(call):
    from apps.payments.event_payouts.errors import PayoutError
    try:
        call()
    except PayoutError as refused:
        return refused.detail["code"]
    return "ok"


def complete(invoke, case, patch):
    from apps.payments.event_payouts import attachment_processing as module
    silence(patch, module, "record")
    created = case.bounds[1] - DAY
    for at, want in ((case.bounds[1] - EDGE, "ok"), (case.bounds[1], "upload_expired"), (case.bounds[1] + EDGE, "upload_expired")):
        freeze(patch, at)
        row = _row(created_at=created)
        assert _outcome(lambda: invoke(row, generation=1, actor=None)) == want, (case.name, at)
        assert row.state == ("uploaded" if want == "ok" else "initiated"), (case.name, at)
    freeze(patch, case.bounds[1] + 9 * DAY)
    done = _row(created_at=created, state="uploaded")  # an already uploaded asset is returned untouched, however late
    assert invoke(done, generation=1, actor=None) is done


def attach(invoke, case, patch):
    from apps.payments.event_payouts import attachment_workflow as module
    silence(patch, module, "record")
    created = case.bounds[1] - DAY
    for at, want in ((case.bounds[1] - EDGE, "ok"), (case.bounds[1], "asset_expired"), (case.bounds[1] + EDGE, "asset_expired")):
        freeze(patch, at)
        row = _row(created_at=created, state="ready")
        assert _outcome(lambda: invoke(row, binding_uuid="b", owner_id=7)) == want, (case.name, at)
        assert (row.state == "attached") is (want == "ok"), (case.name, at)
    freeze(patch, case.bounds[1] + 9 * DAY)
    kept = _row(created_at=created, state="attached")
    assert _outcome(lambda: invoke(kept, binding_uuid="b", owner_id=7)) == "ok"


def hold(invoke, case, patch):
    from apps.payments.event_payouts import attachment_workflow as module, tasks
    silence(patch, module, "record")
    silence(patch, tasks, "queue_retention")
    now = case.now
    freeze(patch, now)
    for until, want in ((now - EDGE, "hold_review_date_required"), (now, "hold_review_date_required"), (now + EDGE, "ok")):
        row = _row(state="ready")
        assert _outcome(lambda: invoke(row, actor=None, reason_code="legal", hold_until=until)) == want, (case.name, until)
        assert (row.legal_hold_until == until) is (want == "ok")
    released = _row(state="ready", legal_hold_until=now, legal_hold_reason_code="legal")
    assert _outcome(lambda: invoke(released, actor=None, reason_code="legal", hold_until=None, release=True)) == "ok"
    assert released.legal_hold_until is None and released.legal_hold_reason_code == ""


def purge_locked(invoke, case, patch):
    from apps.payments.event_payouts import eligibility_workflow, payee_workflow as module, queries
    silence(patch, module, "record")
    patch.setattr(eligibility_workflow, "retention_held", lambda obligation: False)
    patch.setattr(queries, "paid", lambda obligation: 0)
    due = case.bounds[1]
    obligation = NS(pk=1, state="open", approved_minor=0, makerspace=None)

    def payee(**given):
        return NS(obligation_id=1, state="revoked", entries=NS(exists=lambda: False), purge_due_at=due, details="secret", version=0,
                  purged_at=None, pk=2, save=lambda **k: None, **given)
    for now, want in ((due - EDGE, "payee_retention_active"), (due, "ok"), (due + EDGE, "ok")):
        row = payee()
        assert _outcome(lambda: invoke(obligation, row=row, now=now)) == want, (case.name, now)
        assert (row.state == "purged" and row.details == "" and row.purged_at == now) is (want == "ok"), (case.name, now)
    patch.setattr(eligibility_workflow, "retention_held", lambda obligation: True)
    assert _outcome(lambda: invoke(obligation, row=payee(), now=due + DAY)) == "payee_retention_active"


def close_payee(invoke, case, patch):
    from apps.payments.event_payouts import payee_workflow as module
    silence(patch, module, "record")
    patch.setattr(module, "payee_purge_days", lambda: 45)
    anchor = case.bounds[1]
    revision = NS(terminal_financial_at=None, closure_reason_code="", paid_closed_at=1, purge_due_at=None, version=0, pk=1, save=lambda **k: None)
    chain = NS(select_for_update=lambda: chain, exclude=lambda **k: chain, order_by=lambda *a: [revision])
    invoke(NS(payee_revisions=chain, makerspace=None), terminal_at=anchor, reason_code="fully_paid")
    assert revision.purge_due_at == anchor + 45 * DAY and revision.paid_closed_at == anchor and revision.version == 1, case.name
    assert (revision.purge_due_at - anchor) == timedelta(hours=45 * 24)  # elapsed days across any DST change
    revision.terminal_financial_at = anchor  # a closed row is never re-anchored
    invoke(NS(payee_revisions=chain, makerspace=None), terminal_at=anchor + DAY, reason_code="cancelled")
    assert revision.purge_due_at == anchor + 45 * DAY


def import_payee(invoke, case, patch):
    due = case.bounds[1]
    base = {"purge_due_at": due, "state": "revoked", "details": "secret"}
    for now, purged in ((due - EDGE, False), (due, True), (due + EDGE, True)):
        out = invoke(base, now=now, hold_active=False, liability_open=False)
        assert (out["state"] == "purged" and out["details"] == "") is purged, (case.name, now)
        assert (out.get("purged_at") == now) is purged
    for blocked in ({"hold_active": True, "liability_open": False}, {"hold_active": False, "liability_open": True}):
        assert invoke(base, now=due + DAY, **blocked)["state"] == "revoked"
    assert invoke({**base, "_finance_redacted": True}, now=due - DAY, hold_active=True, liability_open=True)["state"] == "purged"


def expire_asset(invoke, case, patch):
    from apps.payments.event_payouts import retention as module
    end = case.bounds[1]
    seen = {}

    @contextmanager
    def locked(asset_id, *, retention=False):
        assert retention is True, "the sweep takes the retention lock"
        yield seen["row"], None

    def expire(row, **given):
        seen["abandoned"] = given["abandoned"]
        return True
    patch.setattr(module, "locked_asset", locked)
    patch.setattr(module, "expire_locked", expire)
    scenarios = (
        (dict(attached_at=None, created_at=end - DAY, expires_at=None), (False, True, True), True),   # abandoned: created + 24 h <= now
        (dict(attached_at=end - DAY, created_at=end - 3 * DAY, expires_at=end), (False, True, True), False),  # attached: expires_at <= now
        (dict(attached_at=end - DAY, created_at=end - 3 * DAY, expires_at=None), (False, False, False), False),  # no anchor yet
    )
    for given, wants, abandoned in scenarios:
        for now, want in zip((end - EDGE, end, end + EDGE), wants, strict=True):
            seen.clear()
            seen["row"] = _row(**given)
            assert bool(invoke(1, now=now)) is want, (case.name, given, now)
            assert (seen.get("abandoned") is abandoned) if want else ("abandoned" not in seen), (case.name, given, now)


def _case(module, name, exercise):
    operation = key(_P + module, name)
    return operation, callable_case(operation, exercise)


CASES = dict([
    _case("attachment_processing", "complete_locked", complete),
    _case("attachment_workflow", "attach_locked", attach),
    _case("attachment_workflow", "hold_locked", hold),
    _case("payee_workflow", "purge_locked", purge_locked),
    _case("payee_workflow", "close_locked", close_payee),
    _case("portable", "import_payee", import_payee),
    _case("retention", "expire_asset", expire_asset),
])


# The registry no longer counts this function; its proof is kept and still runs
# (test_moved_time_rules_de_census_D04).
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/payments/event_payouts/payee_workflow.py::purge_locked",  # the clock is read by the caller
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
