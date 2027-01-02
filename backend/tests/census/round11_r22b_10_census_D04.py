"""Round 22B shard 10 (decisions 627, 760): station replay identity - session and operator-lease expiry are absolute instants.

``ReplayIdentity.live(kind)`` refuses ``session_mismatch`` once ``session_expires_at <= now`` and ``lease_expired`` once
``lease.expires_at <= now`` (equality is expired). The credential / lease / revocation lookups are stand-ins (so the boundary is
isolated from the station catalogue); a live pair is told apart from an expired one because the walk continues to the next gate,
which is arranged to refuse ``permission_revoked`` (no such user).
"""
from datetime import datetime
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22b_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def live(invoke, case, patch):
    from apps.hardware_requests import replay_authorization as module
    from apps.hardware_requests.replay_authorization import ReplayFailure, ReplayIdentity
    end = case.bounds[1]
    token, session = uuid4(), uuid4()
    station = NS(pk=1, makerspace_id=9, kind="front_desk", makerspace=NS())
    credential = NS(is_enabled=True, version=2, public_token=token, station=station)
    patch.setattr(module, "StationCredential", NS(objects=NS(filter=lambda **k: NS(first=lambda: credential))))
    patch.setattr(module, "StationSessionRevocation", NS(objects=NS(filter=lambda **k: NS(exists=lambda: False))))
    patch.setattr(module, "User", NS(objects=NS(filter=lambda **k: NS(first=lambda: None))))
    lease_id = uuid4()

    def code(session_expires_at, lease_expires_at, now):
        lease = NS(revoked_at=None, expires_at=lease_expires_at, station_id=1, makerspace_id=9, actor_id=5, station_version=2,
                   station_session_id=session)
        patch.setattr(module, "StationOperatorLease", NS(objects=NS(filter=lambda **k: NS(first=lambda: lease))))
        identity = ReplayIdentity(station_id=1, session_id=session, version=2, lease_id=lease_id, actor_id=5,
                                  session_expires_at=session_expires_at, public_token=token)
        freeze(patch, now)
        try:
            invoke(identity, "issue")
        except ReplayFailure as refused:
            return refused.code
        return "ok"
    later = datetime.fromisoformat("2100-01-01T00:00:00+00:00")
    assert [code(end, later, at) for at in (end - EDGE, end, end + EDGE)] == [
        "permission_revoked", "session_mismatch", "session_mismatch"], case.name
    assert [code(later, end, at) for at in (end - EDGE, end, end + EDGE)] == [
        "permission_revoked", "lease_expired", "lease_expired"], case.name


_LIVE = key("hardware_requests.replay_authorization", "ReplayIdentity.live")
CASES = {_LIVE: callable_case(_LIVE, live)}
