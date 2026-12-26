"""Family proofs, round 7 (wave 630): check-in, stage and judging windows, freshness, replay age.

Every witness freezes the clock at the boundary -1 / 0 / +1 microsecond in the scenario's New
York day and compares with literal outcomes from the documented contract, never a value read
back from the function under test. Inclusive vs exclusive edges follow the source comments:
check-in download and sync windows are inclusive at both ends, a stage cutoff is inclusive, a
judging window opens inclusively and closes exclusively, the credential freshness window is
inclusive at its older edge.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from django.conf import settings
from django.utils import timezone

from tests.census.adapters.d04_boundaries import edge_probes
from tests.census.adapters.d04_points import Probe
from tests.census.adapters.d04_refusals import Refusal, mixed_adapter
from tests.census.scenarios_census_D04 import EDGE, key

T, F = True, False
INCLUSIVE_CLOSE = (T, T, F)   # live up to and including the boundary
INCLUSIVE_OPEN = (F, T, T)    # live from the boundary on, inclusive


def outcomes(pattern):
    return tuple(Probe(expected=value) for value in pattern)


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def pin(patch, **values):
    for name, value in values.items():
        patch.setattr(settings, name, value)


def checkin_window(case, patch):
    from apps.events.checkin_policy import CheckInWindow

    start, end = case.bounds
    event = NS(starts_at=start, ends_at=end)
    pin(patch, EVENT_CHECKIN_WINDOW_BEFORE_HOURS=24, EVENT_CHECKIN_WINDOW_AFTER_HOURS=2,
        EVENT_CHECKIN_SYNC_GRACE_HOURS=24)
    yield Probe({"event": event}, CheckInWindow(start - timedelta(hours=24), end + timedelta(hours=2),
                                                end + timedelta(hours=26)))
    pin(patch, EVENT_CHECKIN_WINDOW_BEFORE_HOURS=0, EVENT_CHECKIN_WINDOW_AFTER_HOURS=0,
        EVENT_CHECKIN_SYNC_GRACE_HOURS=0)
    yield Probe({"event": event}, CheckInWindow(start, end, end))


def checkin_download(case, patch):
    start, end = case.bounds
    event = NS(starts_at=start, ends_at=end)
    pin(patch, EVENT_CHECKIN_WINDOW_BEFORE_HOURS=24, EVENT_CHECKIN_WINDOW_AFTER_HOURS=2,
        EVENT_CHECKIN_SYNC_GRACE_HOURS=24)
    yield from edge_probes(start - timedelta(hours=24), outcomes(INCLUSIVE_OPEN),
                           lambda at: {"event": event, "now": at})
    yield from edge_probes(end + timedelta(hours=2), outcomes(INCLUSIVE_CLOSE),
                           lambda at: {"event": event, "now": at})


def checkin_sync(case, patch):
    deadline = case.bounds[1] + timedelta(hours=26)
    yield from edge_probes(deadline, outcomes(INCLUSIVE_CLOSE),
                           lambda at: {"lease": {"sync_deadline": deadline}, "now": at})
    yield from edge_probes(deadline, outcomes(INCLUSIVE_CLOSE),
                           lambda at: {"lease": {"sync_deadline": deadline.isoformat()}, "now": at})


def checkin_reported(case, patch):
    start, end = case.bounds
    received = case.now
    pin(patch, EVENT_CHECKIN_CLOCK_SKEW_SECONDS=300)
    wide = {"scan_opens_at": received - timedelta(days=1), "scan_closes_at": received + timedelta(days=1),
            "issued_at": start - timedelta(days=2), "expires_at": received + timedelta(days=1)}
    yield from edge_probes(received + timedelta(seconds=300), outcomes(INCLUSIVE_CLOSE),
                           lambda at: {"reported_at": at, "lease": wide, "received_at": received})
    opens = {**wide, "scan_opens_at": start}
    yield from edge_probes(start, outcomes(INCLUSIVE_OPEN),
                           lambda at: {"reported_at": at, "lease": opens, "received_at": end})
    issued = {**wide, "issued_at": start, "scan_opens_at": start - timedelta(days=1)}
    yield from edge_probes(start, outcomes(INCLUSIVE_OPEN),
                           lambda at: {"reported_at": at, "lease": issued, "received_at": end})
    closes = {**wide, "scan_closes_at": start, "scan_opens_at": start - timedelta(days=1)}
    yield from edge_probes(start, outcomes(INCLUSIVE_CLOSE),
                           lambda at: {"reported_at": at, "lease": closes, "received_at": end})
    expires = {**wide, "expires_at": start, "scan_opens_at": start - timedelta(days=1)}
    yield from edge_probes(start, outcomes(INCLUSIVE_CLOSE),
                           lambda at: {"reported_at": at, "lease": expires, "received_at": end})


def checkin_lease_window(case, patch):
    from apps.events.exceptions import CheckInLeaseWindowChanged

    start, end = case.bounds
    event = NS(starts_at=start, ends_at=end)
    pin(patch, EVENT_CHECKIN_WINDOW_BEFORE_HOURS=24, EVENT_CHECKIN_WINDOW_AFTER_HOURS=2,
        EVENT_CHECKIN_SYNC_GRACE_HOURS=24)
    instants = {"scan_opens_at": start - timedelta(hours=24),
                "scan_closes_at": end + timedelta(hours=2), "sync_deadline": end + timedelta(hours=26)}
    lease = {field: instant.isoformat() for field, instant in instants.items()}
    yield Probe({"event": event, "lease": lease})
    for field, instant in instants.items():
        for changed in (instant - EDGE, instant + EDGE):
            yield Probe({"event": event, "lease": {**lease, field: changed.isoformat()}},
                        error=CheckInLeaseWindowChanged, status=409, codes="checkin_lease_window_changed")


def stage(position=1, **values):
    base = {"position": position, "opens_at": None, "deadline": None, "grace_minutes": 0,
            "late_policy": "reject", "requires_previous": False, "shortlist_after": False}
    return NS(**{**base, **values})


def stage_world(patch, extension=None, shortlisted=False):
    from apps.events.submissions import stage_runtime

    patch.setattr(stage_runtime, "extension_for", lambda row, team_id: extension)
    patch.setattr(stage_runtime, "shortlist_applied", lambda row: shortlisted)


def stage_window_open(case, patch):
    start, end = case.bounds
    event = NS(ends_at=end)
    stage_world(patch)
    cutoff = end + timedelta(minutes=15)
    row = stage(deadline=end, grace_minutes=15)
    yield from edge_probes(cutoff, outcomes(INCLUSIVE_CLOSE),
                           lambda at: {"stage": row, "event": event, "team_id": None, "now": at})
    late = stage(deadline=end, grace_minutes=15, late_policy="accept_flagged")
    yield from edge_probes(cutoff, outcomes((T, T, T)),
                           lambda at: {"stage": late, "event": event, "team_id": None, "now": at})
    later = stage(2, opens_at=start, deadline=end + timedelta(days=1))
    yield from edge_probes(start, outcomes(INCLUSIVE_OPEN),
                           lambda at: {"stage": later, "event": event, "team_id": None, "now": at})
    first = stage(1, opens_at=start, deadline=end)  # stage 1 is open from the start: opens_at is never enforced
    yield Probe({"stage": first, "event": event, "team_id": None, "now": start - EDGE}, True)
    stage_world(patch, extension=NS(until=end + timedelta(hours=2)))
    yield from edge_probes(end + timedelta(hours=2), outcomes(INCLUSIVE_CLOSE),
                           lambda at: {"stage": stage(deadline=end), "event": event, "team_id": 7, "now": at})
    stage_world(patch, shortlisted=True)
    yield Probe({"stage": stage(deadline=end), "event": event, "team_id": None, "now": start}, False)


def stage_window_status(case, patch):
    start, end = case.bounds
    event = NS(ends_at=end)
    stage_world(patch)
    # 28cb7d955: the first stage opens with the event; only a later stage waits for its own opening.
    for position, early in ((2, "upcoming"), (1, "open")):
        row = stage(position, opens_at=start, deadline=end, grace_minutes=0)
        for at, value in zip((start - EDGE, start, start + EDGE), (early, "open", "open")):
            yield Probe({"stage": row, "event": event, "team_id": None, "now": at}, value)
    for policy, after in (("reject", "closed"), ("accept_flagged", "late")):
        row = stage(deadline=end, late_policy=policy)
        yield from edge_probes(end, (Probe(expected="open"), Probe(expected="open"), Probe(expected=after)),
                               lambda at, row=row: {"stage": row, "event": event, "team_id": None, "now": at})
    stage_world(patch, shortlisted=True)
    yield Probe({"stage": stage(deadline=end), "event": event, "team_id": None, "now": start}, "closed")


def stage_active(case, patch):
    start, end = case.bounds
    event = NS(ends_at=end)
    stage_world(patch)
    only = stage(deadline=end)
    yield from edge_probes(end, (Probe(expected=only), Probe(expected=only), Probe(expected=None)),
                           lambda at: {"stages": [only], "event": event, "project": None, "team_id": None, "now": at})
    second = stage(2, opens_at=end + timedelta(hours=1), deadline=end + timedelta(days=2))
    for at in (end + EDGE, second.opens_at - EDGE, second.opens_at):
        yield Probe({"stages": [only, second], "event": event, "project": None, "team_id": None, "now": at}, second)


def stage_team_cutoff(case, patch):
    from apps.events.submissions import stage_runtime

    start, end = case.bounds
    context = NS(event=NS(pk=1), deadline=end, grace_seconds=900, team_id=None)
    patch.setattr(stage_runtime, "stages_for", lambda event_id: [])
    yield Probe({"context": context}, end + timedelta(seconds=900))  # no stages: deadline plus grace, absolute
    patch.setattr(stage_runtime, "extension_for", lambda row, team_id: None)
    patch.setattr(stage_runtime, "stages_for", lambda event_id: [stage(deadline=end, grace_minutes=15)])
    yield Probe({"context": context}, end + timedelta(minutes=15))
    patch.setattr(stage_runtime, "stages_for", lambda event_id: [
        stage(deadline=start, grace_minutes=0), stage(2, deadline=end, grace_minutes=5)])
    yield Probe({"context": context}, end + timedelta(minutes=5))


def decision_open(case, patch):
    end = case.bounds[1]
    event = NS(status="published", ends_at=end)

    def bind(at):
        freeze(patch, at)
        return {"event": event}

    yield from edge_probes(end, outcomes((T, F, F)), bind)
    freeze(patch, end - EDGE)
    yield Probe({"event": NS(status="draft", ends_at=end)}, False)


def crew_open(case, patch):
    from apps.events.hackathons.admission_errors import ProgrammeError

    end = case.bounds[1]
    event = NS(status="published", ends_at=end)

    def bind(at):
        freeze(patch, at)
        return {"event": event}

    refuse = Refusal({}, error=ProgrammeError, code="event_closed")
    yield from edge_probes(end, (Probe(expected=None), refuse, refuse), bind)
    freeze(patch, end - EDGE)
    yield Refusal({"event": NS(status="draft", ends_at=end)}, error=ProgrammeError, code="event_closed")


def scoring_open(case, patch):
    from apps.events.judging.errors import ProgrammeError

    start, end = case.bounds
    refuse = Refusal({}, error=ProgrammeError, code="invalid_transition")
    done = Probe(expected=None)

    def bind(row):
        def inner(at):
            freeze(patch, at)
            return {"round": row}
        return inner

    yield from edge_probes(start, (refuse, done, done), bind(NS(state="open", opens_at=start, closes_at=None)))
    yield from edge_probes(end, (done, refuse, refuse), bind(NS(state="open", opens_at=None, closes_at=end)))
    freeze(patch, start)
    yield Refusal({"round": NS(state="draft", opens_at=None, closes_at=None)}, error=ProgrammeError,
                  code="invalid_transition")


def credential_freshness(case, patch):
    from apps.accounts.social_jwt import SocialTokenError

    freeze(patch, case.now)
    t = case.now.timestamp()
    for auth_time, fresh in ((t - 300, T), (t - 300.001, F), (t, T), (t + 0.001, F), (t - 1, T)):
        yield Probe({"provider": "google", "auth_time": auth_time}, fresh)
    for auth_time in (True, "x", None):
        yield Probe({"provider": "google", "auth_time": auth_time}, False)
    yield Probe({"provider": "github", "auth_time": t}, False)
    yield Probe({"provider": "apple", "auth_time": t - 300}, True)
    yield Probe({"provider": "apple", "auth_time": t - 300.001}, error=SocialTokenError)
    yield Probe({"provider": "oidc:x", "auth_time": None}, False)
    yield Probe({"provider": "oidc:x", "auth_time": t - 300.001}, error=SocialTokenError)


def replay_age(case, patch):
    from apps.hardware_requests.replay_failures import ReplayFailure

    now = case.now
    pin(patch, KIOSK_COMMAND_MAX_AGE_SECONDS=28800)
    freeze(patch, now)
    lease = NS(expires_at=now + timedelta(days=10))
    skew = now + timedelta(minutes=5)
    yield Probe({"envelope": {"client_created_at": skew}, "lease": lease}, skew + timedelta(seconds=28800))
    yield Probe({"envelope": {"client_created_at": skew + EDGE}, "lease": lease},
                error=ReplayFailure, codes="clock_skew")
    envelope = {"client_created_at": now - timedelta(hours=1)}
    soon = NS(expires_at=now + timedelta(hours=2))
    freeze(patch, soon.expires_at - EDGE)
    yield Probe({"envelope": envelope, "lease": soon}, soon.expires_at)
    for at in (soon.expires_at, soon.expires_at + EDGE):
        freeze(patch, at)
        yield Probe({"envelope": envelope, "lease": soon}, error=ReplayFailure, codes="command_expired")
    freeze(patch, now)
    yield Probe({"envelope": {"client_created_at": now - timedelta(seconds=28800)}, "lease": lease},
                error=ReplayFailure, codes="command_expired")  # command age ends exactly now
    yield Probe({"envelope": {"client_created_at": now - timedelta(seconds=28799)}, "lease": lease},
                now + timedelta(seconds=1))


CASES = {key(module, name): mixed_adapter(key(module, name), witnesses) for module, name, witnesses in (
    ("events.checkin_policy", "window_for", checkin_window),
    ("events.checkin_policy", "download_is_open", checkin_download),
    ("events.checkin_policy", "sync_is_open", checkin_sync),
    ("events.checkin_policy", "reported_time_is_valid", checkin_reported),
    ("events.checkin_policy", "require_lease_window", checkin_lease_window),
    ("events.submissions.stage_runtime", "window_open", stage_window_open),
    ("events.submissions.stage_runtime", "window_status", stage_window_status),
    ("events.submissions.stage_runtime", "active_stage", stage_active),
    ("events.submissions.stage_runtime", "team_cutoff", stage_team_cutoff),
    ("events.services_registration_state", "_decision_is_open", decision_open),
    ("events.contributions.crew_workflow", "_open", crew_open),
    ("events.judging.scoring_workflow", "_open", scoring_open),
    ("accounts.reauthentication_providers", "freshness", credential_freshness),
    ("hardware_requests.replay_records", "age", replay_age),
)}
