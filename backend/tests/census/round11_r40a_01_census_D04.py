"""Lot A of the D04 missing register (27 Dec), shard 01: comparisons and calculations proven without a database.

Every case calls the real function with the scenario's instant frozen; only its collaborators are stubbed. The one
selection rule kept here, the guest pass repair (run by shard 03 under ``reconcile_space``), proves that held registrations do not use up its limit.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

STEPS = (-EDGE, timedelta(0), EDGE)


def _freeze(case, patch):
    patch.setattr(timezone, "now", lambda: case.now)


def download_ready(invoke, case, patch):
    _freeze(case, patch)
    for step, ready in zip(STEPS, (False, False, True)):
        job = NS(state="succeeded", result_key="k", result_expires_at=case.now + step)
        assert invoke(None, job) is ready, (case.name, step)
    assert invoke(None, NS(state="succeeded", result_key="k", result_expires_at=None)) is True


def guest_usable(invoke, case, patch):
    from apps.card_designs.wallet import guest
    patch.setattr(guest, "guest_passes_on", lambda space: True)
    patch.setattr(guest, "_holder_can_use", lambda row: True)
    status = next(iter(guest.GuestPass.LIVE_STATUSES))
    for step, usable in zip(STEPS, (False, False, True)):
        row = NS(makerspace=None, status=status, valid_until=case.now + step)
        assert bool(invoke(row, case.now)) is usable, (case.name, step)


def guest_code(invoke, case, patch):
    from apps.card_designs.wallet import guest
    _freeze(case, patch)
    seen = []
    patch.setattr(guest, "_usable", lambda row, now: seen.append(now) or True)
    patch.setattr(guest, "token_for", lambda row: "code")
    assert invoke("pass") == "code" and invoke("pass", case.now - EDGE) == "code"
    assert seen == [case.now, case.now - EDGE], case.name


def shift(invoke, case, patch):
    for seconds in (-1, 0, 1):
        assert invoke(case.now, seconds) == case.now + timedelta(seconds=seconds), case.name


def offsets(invoke, case, patch):
    due = case.now
    row = NS(policy_snapshot={"reminder_offsets": [-3600, -60]}, effective_due_at=due,
             stage_form=NS(reminder_offsets=[-1]), triggered_at=None)
    for step, kept in zip(STEPS, ((-3600, -60), (-60,), (-60,))):
        row.triggered_at = due - timedelta(seconds=3600) + step
        assert invoke(row) == kept, (case.name, step)


def roster(invoke, case, patch):
    _freeze(case, patch)
    for step, is_open in zip(STEPS, (False, False, True)):
        config = NS(team_lock_at=case.now + step)
        assert invoke(config, NS(state="forming")) is is_open, (case.name, step)
        late = NS(state="forming", roster_reopened_until=case.now + step)
        assert invoke(NS(team_lock_at=case.now - timedelta(days=1)), late) is is_open, (case.name, step)


def answers(invoke, case, patch):
    from apps.events import services_registration_own as own
    _freeze(case, patch)
    patch.setattr(own, "closed_by_approval", lambda row: False)
    patch.setattr(own, "form_questions", lambda form: ["q"])
    status = next(iter(own.RESTORABLE))
    for step, may in zip(STEPS, (False, False, True)):
        event = NS(custom_form={}, status=own.Event.Status.PUBLISHED, starts_at=case.now + step)
        row = NS(event=event, status=status)
        assert invoke(row) is may and invoke(row, now=case.now) is may, (case.name, step)


def duration(invoke, case, patch):
    from zoneinfo import ZoneInfo
    for minutes in (1, 1440):
        assert invoke(minutes, now=case.now, zone=ZoneInfo("America/New_York")) == timedelta(minutes=minutes)


def lock_proof(invoke, case, patch):
    from apps.storage_capabilities import verification as module
    age = module.LOCK_PROOF_MAX_AGE
    contract = NS(fingerprint="f")
    for proved_at, kept in ((case.now + EDGE, False), (case.now, True), (case.now - age + EDGE, True),
                            (case.now - age, False)):
        facts = {"object_lock": True, "lock_probe_mode": "m", "lock_probe_retention_seconds": 60,
                 "lock_probe_retained_until": (proved_at + timedelta(seconds=60)).isoformat(), "other": 1}
        previous = NS(configuration_fingerprint="f", facts=facts)
        got = invoke(previous, contract, "m", 60, case.now)
        assert bool(got) is kept and "other" not in got, (case.name, proved_at)


def quota(invoke, case, patch):
    from apps.managed_hosting import extra_quota_counters, extra_quotas
    added = []
    patch.setattr(extra_quota_counters, "month_start", lambda: case.now)
    patch.setattr(extra_quotas, "check_extra_quota", lambda space, code, adding=1: added.append((space, adding)))
    for step, counted in zip(STEPS, (False, True, True)):
        assert invoke(NS(makerspace="own"), NS(created_at=case.now + step)) is counted, (case.name, step)
    assert added == [("own", 1), ("own", 0), ("own", 0)]


def prize_due(invoke, case, patch):
    from apps.events.judging import options
    patch.setattr(options, "option", lambda event, name: 3)
    event = NS(makerspace=NS(timezone="America/New_York"))
    mine, other = NS(member_id=1), NS(created_at=case.now)
    share = NS(member_id=1, created_at=case.now)
    rows = [NS(starts=case.now, recipient_id=2, since=case.now + EDGE)]
    assert invoke(event, case.now, rows, share) == case.now  # another winner's later window is not mine
    due = invoke(event, case.now, [NS(starts=case.now, recipient_id=mine.member_id, since=other.created_at)], share)
    from apps.makerspaces.local_time import add_local_days
    assert due == add_local_days(event.makerspace, case.now, 3) and due > case.now, case.name
    assert invoke(event, None, rows, None) is None
    # Another winner's window counts only when it came back no later than this share was made.
    for step, counts in zip(STEPS, (True, True, False)):
        theirs = [NS(starts=case.now, recipient_id=2, since=share.created_at + step)]
        assert invoke(event, case.now, theirs, share) == (due if counts else case.now), (case.name, step)


def guest_repair(invoke, case, patch):
    """The selection ``reconcile_space`` hands its window to; shard 03 runs it under that operation's key."""
    from apps.events import guest_pass_reconcile as module
    from apps.makerspaces.models import GuestPass
    from apps.operations.cloud_jobs import rotation
    pairs = [(pk, 9) for pk in (5, 4, 3, 2, 1)]
    rows = NS(values_list=lambda *names: list(pairs), filter=lambda pk__in: list(pk__in))
    held = [module.operation_id(9, pk) for pk in (5, 4, 3)]
    patch.setattr(module, "_without_pass", lambda space, now, since: rows)
    patch.setattr(GuestPass, "objects", NS(filter=lambda **kw: NS(values_list=lambda *a, **k: held)))
    patch.setattr(rotation, "take", lambda missing, name, limit, **_more: missing[:limit])
    issued = []
    patch.setattr(module, "_issue", lambda rows, space, pk: issued.append(pk) or 1)
    assert invoke(NS(pk=1), now=case.now, since=case.now, limit=2) == 2 and issued == [2, 1], (case.name, issued)


def _case(module, name, exercise):
    operation = key(module, name)
    return operation, callable_case(operation, exercise)


CASES = dict((
    _case("card_designs.serializers", "CardJobSerializer.get_download_ready", download_ready),
    _case("card_designs.wallet.guest", "_usable", guest_usable),
    _case("card_designs.wallet.guest", "code_for", guest_code),
    _case("events.staged_forms.deadlines", "_shift", shift),
    _case("events.staged_forms.reminders", "_offsets", offsets),
    _case("events.hackathons.team_workflow", "roster_is_open", roster),
    _case("events.services_registration_own", "may_edit_answers", answers),
    _case("events.services_recurrence", "_duration", duration),
    _case("storage_capabilities.verification", "_recent_lock_proof", lock_proof),
    _case("events.registration_quota", "count_against_quota", quota),
    _case("events.judging.prize_reclaim", "_due", prize_due),
))
