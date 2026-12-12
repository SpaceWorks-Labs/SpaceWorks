"""Round 20 shard 04 (decisions 627-elapsed, 760): evidence promotion claim staleness.

* ``evidence.finalization._claim``  a PROMOTING finalization is re-claimable once it has been idle for ``max(EVIDENCE_URL_TTL_SECONDS, 60)`` seconds - an ELAPSED
  duration by design (the window is the URL lifetime, not a calendar day): idle for exactly the window is stale (``updated_at > now - window`` is the guard, so
  equality re-claims), one microsecond less is still owned by the first worker.
"""
from datetime import timedelta

from tests.census.round11_mk_world_census_D04 import fill, stamp
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.scenarios_census_D04 import key


def _promoting(tenant, value):
    from apps.evidence.models import EvidencePhoto, EvidenceUploadFinalization
    photo = fill(EvidencePhoto, tenant.ctx, makerspace=tenant.space)
    state = fill(EvidenceUploadFinalization, tenant.ctx, evidence=photo, status=EvidenceUploadFinalization.Status.PROMOTING)
    stamp(state, updated_at=value)  # updated_at is auto_now: a queryset UPDATE moves it to the boundary
    return photo


def _claim(invoke, tenant, at, row):
    token, result = invoke(row.pk)
    return [row.pk] if token is not None else []


def _stale_after():
    from django.conf import settings
    return timedelta(seconds=max(settings.EVIDENCE_URL_TTL_SECONDS, 60))


_CLAIM = key("evidence.finalization", "_claim")
CASES = {_CLAIM: liveness(_CLAIM, ((_promoting, "due_lte", _stale_after),), _claim, flag=True, per_probe=True, scoped=False)}
DATABASE_CASES = set(CASES)
