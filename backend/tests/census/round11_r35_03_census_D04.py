"""Round 35 shard 03 (decisions 627, 760, 1016): resource-grant invitation redemption and the artifact upload replay (elapsed instants, New York world).

* ``makerspaces.resource_grants_services.redeem_invite``  concrete adapter = the booking staff-grant one (``tests/bookings/test_resource_grant_invites`` world). An invitation lives seven elapsed days from its creation:
  at ``expires_at - 1us`` it redeems, at ``expires_at`` and after it is ``NotFound`` (``expires_at <= now``).
* ``makerspaces.storage_reservations.replay_artifact_upload``  a pending artifact's presign is renewed for ``floor(expires_at - now) - 1`` seconds and refused when that is below one second: with 2 s left it signs with ttl 1,
  one microsecond later it is refused. Second world (free profile): the physical object reservation's own, earlier horizon bounds the ttl the same way. The SDK signer and capacity identity are doubled.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from rest_framework.exceptions import NotFound, ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

SECOND = timedelta(seconds=1)


def redeem(invoke, case, patch):
    from apps.bookings import services_staff_grants as services
    from tests.bookings.staff_grant_helpers import grant_fixture
    tenant, manager, user, resource, grant, _member = grant_fixture(slug="r35-" + uuid4().hex[:10])
    grant.delete()
    freeze(patch, case.now)
    row, token = services.create_invite(resource, actor=manager, permissions=["check_in"])
    assert row.expires_at == case.now + timedelta(days=7), case.name
    for at in (row.expires_at, row.expires_at + EDGE):
        freeze(patch, at)
        with pytest.raises(NotFound):
            invoke(services.ADAPTER, token, actor=user)
    freeze(patch, row.expires_at - EDGE)
    got = invoke(services.ADAPTER, token, actor=user)
    assert got.user == user and got.space == resource, case.name


def _artifact(case, patch, *, physical):
    from types import SimpleNamespace as NS
    from django.conf import settings
    from apps.machines import service_storage
    from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
    from apps.operations.cloud_quotas import storage as capacity
    from apps.storage_capabilities import presigning
    from tests.census.adapters.d04_world import seed_world
    space = seed_world(case.now).space
    end = case.bounds[1]
    object_key = f"adapter-artifacts/{space.pk}/1/{uuid4().hex}"
    StorageQuotaReservation.objects.create(
        makerspace=space, object_key=object_key, final_key=object_key, staging_key="staging/" + object_key,
        bucket=settings.AWS_STORAGE_BUCKET_NAME, final_bucket=settings.AWS_STORAGE_BUCKET_NAME,
        storage_endpoint=settings.AWS_S3_ENDPOINT_URL or "", kind="public_image", size_bytes=4, expires_at=end)
    horizon = end
    if physical:
        from apps.operations.models import CloudObjectAccount, CloudObjectReservation
        horizon = end - timedelta(minutes=10)
        patch.setattr(capacity, "identity_for", lambda client, bucket: "r35-identity")
        account = CloudObjectAccount.objects.create(identity="r35-identity")
        CloudObjectReservation.objects.create(key=capacity.object_digest("r35-identity", "staging/" + object_key),
                                              account=account, bytes=4, expires_at=horizon)
    signed = []
    patch.setattr(service_storage, "_client", lambda: object())
    patch.setattr(service_storage, "_public_client", lambda: object())
    patch.setattr(presigning, "presign_upload", lambda *a, **kw: signed.append(kw["ttl"]) or {"ttl": kw["ttl"]})
    return NS(object_key=object_key, makerspace_id=space.pk, size_bytes=4, content_type="image/jpeg"), horizon, signed


def replay(physical):
    def run(invoke, case, patch):
        from django.db import transaction
        from django.test import override_settings
        free = override_settings(SPACEWORKS_DEPLOYMENT_PROFILE="free", FREE_MAX_PROMOTION_BYTES=16 * 1024 * 1024) if physical else override_settings()
        with free:
            _run(invoke, case, patch, physical)
    return run


def _run(invoke, case, patch, physical):
    from django.db import transaction
    artifact, horizon, signed = _artifact(case, patch, physical=physical)
    for left, ttl in ((3 * SECOND, 2), (2 * SECOND, 1)):
        freeze(patch, horizon - left)
        with transaction.atomic():
            assert invoke(artifact, 1000) == {"ttl": ttl}, (case.name, left)
    for left in (2 * SECOND - EDGE, SECOND, EDGE, -SECOND):
        freeze(patch, horizon - left)
        with transaction.atomic(), pytest.raises(ValidationError):
            invoke(artifact, 1000)
    assert signed == [2, 1], case.name


_R, _P = key("makerspaces.resource_grants_services", "redeem_invite"), key("makerspaces.storage_reservations", "replay_artifact_upload")
CASES = {_R: callable_case(_R, redeem), _P: callable_case(_P, lambda invoke, case, patch: (replay(False)(invoke, case, patch), replay(True)(invoke, case, patch)))}
DATABASE_CASES = set(CASES)
