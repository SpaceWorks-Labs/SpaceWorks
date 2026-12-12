"""Round 11 round-8 shard 13 (decision 832): hosting-request retention (``hosting_requests.retention.sweep``).

Every rule compares a stored instant with ``now`` STRICTLY (``<``), so each stored column gets ``due_lt`` at the three probe
clocks (``end - 1us`` / ``end`` / ``end + 1us`` of the New York scenario day); each probe gets a fresh request because the sweep
moves it:

* an unconfirmed PUBLIC submission is DELETED once ``verification_expires_at < now``
* a dead request is REDACTED 90 days after it died (``now - 90d``): rejected (``decided_at``), withdrawn (``withdrawn_at``),
  changes-requested (``changes_requested_at``) and an invitation never completed (``invite_expires_at``)

Crediting the Celery wrapper ``hosting_requests.tasks.sweep_hosting_requests_task`` and its Beat entry follows from this proof.
"""
from datetime import timedelta

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r8_world_census_D04 import ZERO, liveness
from tests.census.scenarios_census_D04 import key

RETENTION = timedelta(days=90)


def _request(tenant, value, *, status, source="public", **shape):
    from apps.hosting_requests.models import HostingRequest
    return fill(HostingRequest, tenant.ctx, status=status, source=source, inviter_kind="" if source == "public" else shape.pop("inviter_kind"),
                space_name="r8-" + value.date().isoformat(), **shape)


def _inviter():
    from apps.hosting_requests.models import HostingRequest
    return HostingRequest.InviterKind.values[0]


def _unverified(tenant, value):
    return _request(tenant, value, status="pending_verification", verification_expires_at=value)


def _rejected(tenant, value):
    return _request(tenant, value, status="rejected", decided_at=value, rejection_reason="r8")


def _withdrawn(tenant, value):
    return _request(tenant, value, status="withdrawn", withdrawn_at=value)


def _unanswered(tenant, value):
    return _request(tenant, value, status="changes_requested", changes_requested_at=value, changes_note="r8")


def _invited(tenant, value):
    return _request(tenant, value, status="invited", source="invited", invite_expires_at=value,
                    inviter_kind=_inviter())


def _swept(invoke, tenant, at, row):
    """The request is reported when the sweep deleted it or redacted it."""
    from apps.hosting_requests.models import HostingRequest
    invoke(now=at)
    left = HostingRequest.objects.filter(pk=row.pk).first()
    return [row.pk] if left is None or left.redacted_at is not None else []


_CHECKS = ((_unverified, "due_lt", ZERO), (_rejected, "due_lt", RETENTION), (_withdrawn, "due_lt", RETENTION),
           (_unanswered, "due_lt", RETENTION), (_invited, "due_lt", RETENTION))
_OPERATION = key("hosting_requests.retention", "sweep")
CASES = {_OPERATION: liveness(_OPERATION, _CHECKS, _swept, scoped=False, per_probe=True)}
DATABASE_CASES = set(CASES)
