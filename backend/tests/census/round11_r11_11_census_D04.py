"""Round 11 round-11 shard 11 (decision 832): presence expiry - the sweep and the "your check-in ended" notice.

One ``PresenceSession`` family, stored-instant ``liveness`` rows (``round11_r5_world``: a fresh persisted tenant per check, the New York scenario
day's END probed at ``end - 1us`` / ``end`` / ``end + 1us``):

* ``presence.tasks.sweep_presence``  an open session whose ``expires_at <= now`` is closed AT the instant (inclusive: ``ended_at = expires_at``,
  reason ``expired``) and stays open one microsecond before
* ``presence.notifications.eligible``  the expiry notice is deliverable only while ``expires_at >= now - 10 min`` (ELAPSED minutes, inclusive)
* ``presence.services.renewable_session``  an expired session is renewable in ``[expires_at, expires_at + 10 min]``: nothing to renew while
  ``expires_at > now`` and refused once ``expires_at < now - 10 min`` (two checks on the same stored instant)
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_mm_world_census_D04 import new_member, presence
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import ZERO, effect
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)
TEN = timedelta(minutes=10)


def _open(tenant, value):
    return presence(tenant, value - HOUR, value, account=new_member(tenant.space, "sw")[0])  # one open session per account


def _expired(tenant, value):
    from apps.presence.models import PresenceSession
    row = presence(tenant, value - HOUR, value, ended_at=value)
    PresenceSession.objects.filter(pk=row.pk).update(end_reason="expired")
    return PresenceSession.objects.get(pk=row.pk)


def _sweep(invoke, tenant, at, row):
    invoke(now=at)


def _notice(invoke, tenant, at, row):
    envelope = NS(recipient=tenant.member, recipient_id=tenant.member.pk, makerspace=tenant.space, makerspace_id=tenant.space.pk,
                  source_id=row.pk, revision=row.revision)
    return [row.pk] if invoke(envelope) else []


def _renewable(invoke, tenant, at, row):
    return [row.pk] if invoke(tenant.member, tenant.space) is not None else []


_T, _N, _S = "presence.tasks", "presence.notifications", "presence.services"
CASES = {
    key(_T, "sweep_presence"): liveness(key(_T, "sweep_presence"), ((_open, "due_lte", ZERO),),
                                        effect(_sweep, lambda row: row.ended_at is not None), scoped=False, per_probe=True),
    key(_N, "eligible"): liveness(key(_N, "eligible"), ((_expired, "live_gte", TEN),), _notice, scoped=False),
    key(_S, "renewable_session"): liveness(key(_S, "renewable_session"), ((_expired, "due_lte", ZERO), (_expired, "live_gte", TEN)),
                                           _renewable, scoped=False),
}
DATABASE_CASES = set(CASES)
