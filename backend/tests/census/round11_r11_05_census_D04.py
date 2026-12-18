"""Round 11 round-11 shard 05 (decision 832): public handles (30-day cooldown / release delay) and the evidence claim lease.

Each probe gets a FRESH persisted tenant (the claim / release changes the row, so one row cannot serve the next probe); the clock sits at
``end - 1us``, ``end`` and ``end + 1us`` around the New York scenario day's end:

* ``public_profile_handles.claim_handle`` / ``public_page_handles.claim_locked``  a handle may change once ``now >= changed_at + 30 d``
  (ELAPSED hours, inclusive: allowed AT the instant, refused one microsecond before)
* ``public_profile_handles.release_handle`` / ``public_page_handles.release_locked``  the retired name stays reserved for exactly
  ``HANDLE_RELEASE_DELAY`` (30 ELAPSED days) from the release instant, never to a local midnight
* ``evidence.services_retention._claim``  an expiry claim whose lease is older than ``EVIDENCE_URL_TTL_SECONDS`` (min 60 s) can be taken
  over; a younger one is never stolen (``claimed_at > now - ttl``)
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.round11_r8_world_census_D04 import new_user
from tests.census.scenarios_census_D04 import EDGE, key

COOLDOWN = timedelta(days=30)


def _handle():
    return "r11-" + uuid4().hex[:10]


def _probes(case):
    end = case.bounds[1]
    return end, ((end - EDGE, False), (end, True), (end + EDGE, True))


def _changed(call):
    try:
        call()
    except ValidationError:
        return False
    return True


def claim_user_handle(invoke, case, patch):
    from apps.makerspaces.models_profiles import PublicHandle
    end, probes = _probes(case)
    for at, allowed in probes:
        user = new_user("h")
        PublicHandle.objects.create(user=user, handle=_handle(), changed_at=end - COOLDOWN)
        freeze(patch, at)
        assert _changed(lambda: invoke(user, _handle())) is allowed, (case.name, at)


def claim_space_handle(invoke, case, patch):
    from apps.makerspaces.models_profiles import PublicHandle
    from apps.makerspaces.public_page_handles import PageConflict
    end, probes = _probes(case)
    for at, allowed in probes:
        own = tenants(mk_world(case))[0]
        PublicHandle.objects.create(makerspace=own.space, handle=_handle(), changed_at=end - COOLDOWN)
        freeze(patch, at)
        try:
            invoke("makerspace", own.space, _handle())
            moved = True
        except PageConflict:
            moved = False
        assert moved is allowed, (case.name, at)


def _reserved_for_delay(case, old):
    from apps.makerspaces.models_profiles import PublicHandleRedirect
    redirect = PublicHandleRedirect.objects.get(handle=old)
    assert redirect.released_at == case.bounds[1] and redirect.expires_at == case.bounds[1] + COOLDOWN, case.name


def release_user_handle(invoke, case, patch):
    from apps.makerspaces.models_profiles import PublicHandle
    user, old = new_user("h"), _handle()
    PublicHandle.objects.create(user=user, handle=old, changed_at=case.now)
    freeze(patch, case.bounds[1])
    invoke(user)
    assert not PublicHandle.objects.filter(user=user).exists(), case.name
    _reserved_for_delay(case, old)


def release_space_handle(invoke, case, patch):
    from apps.makerspaces.models_profiles import PublicHandle
    own, old = tenants(mk_world(case))[0], _handle()
    PublicHandle.objects.create(makerspace=own.space, handle=old, changed_at=case.now)
    freeze(patch, case.bounds[1])
    invoke("makerspace", own.space, None)
    assert not PublicHandle.objects.filter(makerspace=own.space).exists(), case.name
    _reserved_for_delay(case, old)


def evidence_claim(invoke, case, patch):
    from apps.evidence.models import EvidencePhoto
    from apps.evidence.retention_policy import effective_retention_days
    from apps.evidence.retention_models import EvidenceObjectRetentionState
    end, probes = _probes(case)
    lease = timedelta(seconds=max(settings.EVIDENCE_URL_TTL_SECONDS, 60))
    for at, takeover in probes:
        own = tenants(mk_world(case))[0]
        freeze(patch, end - timedelta(days=effective_retention_days(own.space.pk) + 1))
        photo = EvidencePhoto.objects.create(makerspace=own.space, evidence_type=EvidencePhoto.EvidenceType.ISSUE,
                                             object_key=f"evidence/{uuid4().hex}", uploaded_by=own.actor)
        EvidenceObjectRetentionState.objects.create(evidence=photo, status="expiring", claim_token=uuid4(),
                                                    claimed_at=end - lease)
        assert (invoke(photo.pk, now=at) is not None) is takeover, (case.name, at)


_P = "makerspaces.public_profile_handles"
_G = "makerspaces.public_page_handles"
_E = "evidence.services_retention"
CASES = {key(module, name): callable_case(key(module, name), exercise) for module, name, exercise in (
    (_P, "claim_handle", claim_user_handle), (_G, "claim_locked", claim_space_handle),
    (_P, "release_handle", release_user_handle), (_G, "release_locked", release_space_handle),
    (_E, "_claim", evidence_claim))}
DATABASE_CASES = set(CASES)
