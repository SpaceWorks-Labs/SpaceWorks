"""Round 12 shard 03 (decisions 832, 898): declined-slug hold, PII window, loan return window, kiosk replay claims.

Stored-instant ``liveness`` rows on the same probe clocks (``end - 1us``, ``end``, ``end + 1us`` of the New York scenario day's END; a fresh tenant per check):

* ``services_review.assert_slug_available``  a declined organization holds its slug for ``SLUG_HOLD_DAYS`` ELAPSED days: refused while ``until > now``, released AT ``until``
* ``pii_access.close_grant``  an open PII window closes as EXPIRED when ``expires_at <= now`` (inclusive), otherwise as CLOSED
* ``availability_window.window_availability``  a loan counts as back before the window while ``return_due_at >= now`` (inclusive) and only for a window that
  starts strictly after ``now``
* ``replay_claims.claim_locked``  a claim younger than ``KIOSK_REPLAY_CLAIM_TIMEOUT_SECONDS`` blocks a second one (``claimed_at > now - timeout``, strict)
* ``replay_cleanup.cleanup_replay_commands``  a prepared command past ``expires_at <= now`` is failed; a finished one is deleted once ``completed_at <= now - retention``
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, effect, loan, product_of
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
_ORG = make("apps.organizations.models.Organization", "updated_at", review_status="declined")
_GRANT = make("apps.accounts.models_pii_access.PlatformPiiAccessGrant", "expires_at", reason="census window reason",
              opened_at=lambda tenant, value: value - HOUR)

def _station(tenant, value):
    from apps.makerspaces.models_stations import Station
    return fill(Station, tenant.ctx, makerspace=tenant.space, name="s-" + uuid4().hex[:10])


_CLAIMED = make("apps.hardware_requests.models_replay.ReplayCommand", "claimed_at", state="claimed", station=_station, sequence=1, operation_version=1, claim_token=lambda tenant, value: uuid4(),
                client_created_at=lambda tenant, value: value - HOUR, expires_at=lambda tenant, value: value + DAY)
_PREPARED = make("apps.hardware_requests.models_replay.ReplayCommand", "expires_at", state="prepared", station=_station, sequence=1, operation_version=1,
                 client_created_at=lambda tenant, value: value - HOUR)
_FINISHED = make("apps.hardware_requests.models_replay.ReplayCommand", "completed_at", state="succeeded", station=_station, sequence=1, operation_version=1,
                 client_created_at=lambda tenant, value: value - 10 * DAY, expires_at=lambda tenant, value: value - 5 * DAY)


def _slug(invoke, tenant, at, row):
    from apps.organizations.services_console import OrganizationConflict
    try:
        invoke(row.slug, actor=None)  # a release by the system: who asked is not under proof
    except OrganizationConflict:
        return [row.pk]
    return []


def _failed(row):
    return row.state == "failed"


def _grant_clock(patch, at):
    from apps.accounts import pii_access
    freeze(patch, at)
    patch.setattr(pii_access, "is_platform_superadmin", lambda viewer: True)


def _close(invoke, tenant, at, row):
    invoke(tenant.actor, row)


def _was_expired(row):
    return row.close_reason == "expired"


def _claim(invoke, tenant, at, row):
    from apps.hardware_requests.replay_failures import ReplayFailure
    try:
        invoke(row)
    except ReplayFailure:
        return [row.pk]
    return []


def _cleanup(invoke, tenant, at, row):
    invoke(now=at)


def _window(starts):
    def call(invoke, tenant, at, row):
        product = product_of(tenant)
        product.issued_quantity = 5
        begin = starts(row)
        result = invoke([product], begin, begin + DAY, now=at)
        return [row.pk] if result[product.pk]["back_before_window"] > 0 else []
    return call


def _due_loan(tenant, value):
    from apps.hardware_requests.models import HardwareRequestItem
    request = loan(tenant, value, field="return_due_at")
    HardwareRequestItem.objects.create(request=request, product=product_of(tenant), requested_quantity=2,
                                       accepted_quantity=2, issued_quantity=2)
    return request


def _compose(*adapters):
    def run(scenario, patch):
        for adapter in adapters:
            adapter(scenario, patch)
    return run


_S, _P, _W, _C, _K = ("organizations.services_review", "accounts.pii_access",
                          "inventory.availability_window", "hardware_requests.replay_claims", "hardware_requests.replay_cleanup")
_CLEAN = key(_K, "cleanup_replay_commands")
_WINDOW = key(_W, "window_availability")
CASES = {
    key(_S, "assert_slug_available"): liveness(key(_S, "assert_slug_available"), ((_ORG, "live_gt", timedelta(days=30)),), _slug,
                                               scoped=False, per_probe=True),
    key(_P, "close_grant"): liveness(key(_P, "close_grant"), ((_GRANT, "due_lte", ZERO),), effect(_close, _was_expired),
                                     scoped=False, per_probe=True, clock=_grant_clock),
    _WINDOW: _compose(
        liveness(_WINDOW, ((_due_loan, "live_gte", ZERO),), _window(lambda row: row.return_due_at + 10 * DAY),
                 flag=True),
        liveness(_WINDOW, ((_due_loan, "live_gt", ZERO),), _window(lambda row: row.return_due_at), flag=True)),
    key(_C, "claim_locked"): liveness(key(_C, "claim_locked"), ((_CLAIMED, "live_gt", lambda: timedelta(seconds=settings.KIOSK_REPLAY_CLAIM_TIMEOUT_SECONDS)),),
                                      _claim, scoped=False, per_probe=True),
    _CLEAN: _compose(
        liveness(_CLEAN, ((_PREPARED, "due_lte", ZERO),), effect(_cleanup, _failed), scoped=False, per_probe=True),
        liveness(_CLEAN, ((_FINISHED, "due_lte", lambda: timedelta(seconds=settings.KIOSK_REPLAY_RETENTION_SECONDS)),),
                 effect(_cleanup, None), scoped=False, per_probe=True)),
}
DATABASE_CASES = set(CASES)
