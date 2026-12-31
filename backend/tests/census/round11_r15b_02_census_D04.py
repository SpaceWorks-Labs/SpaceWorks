"""Round 15 lane B shard 02 (decisions 760, 898): pure functions that compare / add ELAPSED durations or read a date string - the real function runs on stand-in rows.

Every instant is anchored on the scenario (``now`` / the New York day end), so the five scenarios move the absolute instants across the spring / fall DST change, month, leap and year ends.

* ``platform_checks.backup_check``         age of the last good backup: warn strictly after 1.5 x cadence, error strictly after 3 x cadence
* ``cancellation_restore.require_restorable``  undo window ``cancelled_at <= now < cancelled_at + 5 min``
* ``event_payouts.retention.capture_state``  a finance asset is "retry_retention" once ``expires_at <= now`` and nothing holds it
* ``presence.anthias_sync.asset_payload``   the player asset starts at ``now`` and ends 3650 ELAPSED days later (UTC wall text with the Z suffix)
* ``machines.lockout_batch._schedule``      a schedule's ``next_due`` date text is kept as the calendar day, never shifted by a zone
* ``machines.service_queue_eta_core.lane_summary`` / ``service_queue_eta_records.project``  ETA = now + whole 5-minute steps (elapsed minutes)
* ``presence.anthias_networks.service_networks``  the network answer is cached while ``monotonic - at <= 300`` and recomputed strictly after
* ``storage_capabilities.budget.checkpoint``  the call budget is exhausted once ``monotonic >= deadline - 1``
* ``makerspaces.notifications_guest_passes._content``  ``valid_until`` is printed on the SPACE's wall clock (New York), not UTC
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.scenarios_census_D04 import EDGE, key
from tests.census.adapters.d04_callables import callable_case

MIN = timedelta(minutes=1)


def _backup_check(operation):
    def exercise(invoke, case, patch):
        now = case.now
        cadence = 60

        def status(age):
            data = {"has_error": False, "status": "ok", "automatic_enabled": True, "cadence_minutes": cadence,
                    "last_success_at": now - age}
            return invoke(data, now)[0]["status"]
        unit = timedelta(minutes=cadence)
        assert [status(unit * 1.5 - EDGE), status(unit * 1.5), status(unit * 1.5 + EDGE)] == ["ok", "ok", "warn"]
        assert [status(unit * 3 - EDGE), status(unit * 3), status(unit * 3 + EDGE)] == ["warn", "warn", "error"]
        data = {"has_error": False, "status": "ok", "automatic_enabled": True, "cadence_minutes": cadence, "last_success_at": None}
        assert invoke(data, now)[0]["status"] == "warn"
    return callable_case(operation, exercise)


def _restorable(operation):
    def exercise(invoke, case, patch):
        from apps.operations.cancellation_restore import RESTORE_WINDOW, RestoreRefused
        cancelled = case.bounds[1]
        row = NS(status="cancelled", status_before_cancel="accepted", cancelled_at=cancelled)

        def call(now):
            try:
                return invoke(row, now=now, cancelled_status="cancelled", allowed_statuses=("accepted",))
            except RestoreRefused as refused:
                return refused.detail["code"]
        assert RESTORE_WINDOW == 5 * MIN
        assert call(cancelled - EDGE) == "window_expired"
        assert call(cancelled) == "accepted"
        assert call(cancelled + RESTORE_WINDOW - EDGE) == "accepted"
        assert call(cancelled + RESTORE_WINDOW) == "window_expired"
    return callable_case(operation, exercise)


def _capture(operation):
    def exercise(invoke, case, patch):
        end = case.bounds[1]

        def row(**given):
            return NS(**{"state": "ready", "legal_hold_reason_code": "", "legal_hold_until": None, "obligation_id": None,
                         "expires_at": end, **given})
        assert [invoke(row(), now=end - EDGE), invoke(row(), now=end), invoke(row(), now=end + EDGE)] == [
            "canonical", "retry_retention", "retry_retention"]
        assert invoke(row(legal_hold_reason_code="legal"), now=end + EDGE) == "canonical"
        assert invoke(row(expires_at=None), now=end + EDGE) == "canonical"
        assert invoke(row(state="expired"), now=end + EDGE) == "omit"
    return callable_case(operation, exercise)


def _asset_payload(operation):
    def exercise(invoke, case, patch):
        from apps.presence.anthias_sync import ASSET_YEARS
        assert ASSET_YEARS == 10  # the length itself: a changed number fails
        from apps.presence import anthias_sync as sync
        patch.setattr(sync, "display_url", lambda row: "https://example.test/screen")
        patch.setattr(sync, "cycle_seconds", lambda row: 30)
        now = case.now.astimezone(UTC)
        payload = invoke(NS(name="Lobby", pk=7), 3, now)
        text = "%Y-%m-%dT%H:%M:%SZ"
        assert payload["start_date"] == now.strftime(text)
        ended = datetime.fromtimestamp(now.timestamp() + sync.ASSET_YEARS * 365 * 86400, UTC)
        assert payload["end_date"] == ended.strftime(text)
        assert payload["play_order"] == 3 and payload["name"].endswith("(#7)")
    return callable_case(operation, exercise)


def _schedule(operation):
    def exercise(invoke, case, patch):
        item = {"trigger": "days", "next_due": case.day, "usage_hours": None, "job_count": None, "hours": None, "jobs": None}
        assert invoke(item).next_due == case.date
        assert invoke({**item, "next_due": case.day + "T23:59:59+00:00"}).next_due == case.date
        import json
        assert invoke(json.dumps(item)).next_due == case.date
        assert invoke({**item, "usage_hours": "12.5", "hours": "3.25", "jobs": 4}).hours == Decimal("3.25")
    return callable_case(operation, exercise)


def _lane_summary(operation):
    def exercise(invoke, case, patch):
        now = case.now
        lane = NS(reasons=(), known=True, length=2, free=0.0)
        timeline = NS(machines={1: object()}, lanes={1: lane}, running=[])
        got = []
        for free in (0.0, 5.0, 5.000001, 10.0):
            lane.free = free
            summary = invoke(now, timeline, 1)
            got.append((summary["eta_minutes"], summary["estimated_clear_at"]))
        assert got == [(0, now), (5, now + 5 * MIN), (10, now + 10 * MIN), (10, now + 10 * MIN)]
        assert invoke(now, timeline, 9)["estimated_clear_at"] is None
    return callable_case(operation, exercise)


def _project(operation):
    def exercise(invoke, case, patch):
        now = case.now
        forecast = NS(reasons=(), start=4.9, finish=12.0, actual_start=None)
        out = invoke(now, forecast)
        assert (out["start_in_minutes"], out["finish_in_minutes"]) == (5, 15)
        assert out["estimated_start_at"] == now + 5 * MIN and out["estimated_finish_at"] == now + 15 * MIN
        started = NS(reasons=(), start=0.0, finish=5.0, actual_start=now - 7 * MIN)
        assert invoke(now, started)["estimated_start_at"] == now - 7 * MIN
    return callable_case(operation, exercise)


def _networks(operation):
    def exercise(invoke, case, patch):
        from apps.presence.anthias_networks import CACHE_SECONDS
        assert CACHE_SECONDS == 300  # the length itself: a changed number fails
        from apps.presence import anthias_networks as networks
        calls = []
        for name in ("_configured", "_connected", "_own_addresses"):
            patch.setattr(networks, name, lambda _n=name: calls.append(_n) or [])
        patch.setitem(networks._cache, "at", None)
        patch.setitem(networks._cache, "value", ())
        clock = [1000.0]
        patch.setattr(networks, "time", NS(monotonic=lambda: clock[0]))
        invoke()
        assert len(calls) == 3
        clock[0] = 1000.0 + networks.CACHE_SECONDS
        invoke()
        assert len(calls) == 3
        clock[0] = 1000.0 + networks.CACHE_SECONDS + 0.001
        invoke()
        assert len(calls) == 6
    return callable_case(operation, exercise)


def _checkpoint(operation):
    def exercise(invoke, case, patch):
        from apps.storage_capabilities import budget
        from apps.storage_capabilities.contracts import CapabilityError
        clock = [500.0]
        patch.setattr(budget, "time", NS(monotonic=lambda: clock[0]))
        token = budget._budget.set((600.0, lambda: True))
        try:
            def state(at):
                clock[0] = at
                try:
                    invoke()
                except CapabilityError as refused:
                    return refused.code
                return "ok"
            assert [state(598.999), state(599.0), state(600.0)] == ["ok", "storage_budget_exhausted", "storage_budget_exhausted"]
        finally:
            budget._budget.reset(token)
    return callable_case(operation, exercise)


def _guest_content(operation):
    def exercise(invoke, case, patch):
        from apps.makerspaces import notifications_guest_passes as module
        patch.setattr(module, "body", lambda title, text, link: text)
        patch.setattr(module, "local_link", lambda space, kind: "/link")
        space = NS(name="Census", timezone="America/New_York", pk=1)
        for until in (case.bounds[1] - EDGE, case.bounds[1], case.now):
            text = invoke(NS(makerspace=space, valid_until=until), "guest_pass_issued")
            local = until.astimezone(ZoneInfo("America/New_York"))
            assert f"{local:%Y-%m-%d %H:%M} ({local.tzname()})" in text
    return callable_case(operation, exercise)


_E = "machines.service_queue_eta"
CASES = {
    key("operations.platform_checks", "backup_check"): _backup_check(key("operations.platform_checks", "backup_check")),
    key("operations.cancellation_restore", "require_restorable"): _restorable(key("operations.cancellation_restore", "require_restorable")),
    key("payments.event_payouts.retention", "capture_state"): _capture(key("payments.event_payouts.retention", "capture_state")),
    key("presence.anthias_sync", "asset_payload"): _asset_payload(key("presence.anthias_sync", "asset_payload")),
    key("machines.lockout_batch", "_schedule"): _schedule(key("machines.lockout_batch", "_schedule")),
    key(_E + "_core", "lane_summary"): _lane_summary(key(_E + "_core", "lane_summary")),
    key(_E + "_records", "project"): _project(key(_E + "_records", "project")),
    key("presence.anthias_networks", "service_networks"): _networks(key("presence.anthias_networks", "service_networks")),
    key("storage_capabilities.budget", "checkpoint"): _checkpoint(key("storage_capabilities.budget", "checkpoint")),
    key("makerspaces.notifications_guest_passes", "_content"): _guest_content(key("makerspaces.notifications_guest_passes", "_content")),
}
