"""Round 32 lane B shard 01 (decisions 627, 760, 1016): clock STAMPS and the public-handle reservation window.

A stamp row records the call instant and nothing else; its proof freezes ``timezone.now`` (or the module's own ``datetime``) at the scenario
instant and asserts the persisted column equals it. The handle rows additionally prove the strict ``expires_at > now`` reservation boundary.

* ``admin_api.views_membership_plan_archive._set_archived``  ``archived_at`` = call instant on archive, cleared on restore.
* ``makerspaces.membership_titles.set_archived``  same stamp on a title.
* ``makerspaces.guest_pass_lifecycle.stamp_waiver``  ``waiver_accepted_at`` = call instant (``now`` defaults to the clock).
* ``makerspaces.migration_support.fixed_roles_audit.record``  the audit row's ``created_at`` is the module's own ``datetime.now(UTC)``.
* ``makerspaces.account_profile_purge.purge_account_profile``  the purged person's handle is retired for exactly 30 ELAPSED days from the call.
* ``makerspaces.public_profile_handles.claim_for_signup`` / ``claim_default_handle``  a retired name is taken while ``expires_at > now`` and free at
  ``expires_at == now``; a claim backdates ``changed_at`` by the 30-day cooldown from the call instant.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key


def archive(invoke, case, patch):
    from apps.makerspaces.models import MembershipPlan
    world = mk_world(case)
    plan = MembershipPlan.objects.create(makerspace=world.space, name="Archive me", interval="monthly", amount=0)
    freeze(patch, case.now)
    assert invoke(world.actor, plan, True).archived_at == case.now, case.name
    freeze(patch, case.now + timedelta(days=1))
    assert invoke(world.actor, plan, True).archived_at == case.now, (case.name, "re-archiving must not move the stamp")
    assert invoke(world.actor, plan, False).archived_at is None, case.name


def title_archive(invoke, case, patch):
    from apps.makerspaces.models_membership_records import MembershipTitle
    world = mk_world(case)
    title = MembershipTitle.objects.create(makerspace=world.space, name="Elder")
    freeze(patch, case.now)
    assert invoke(world.actor, title, True).archived_at == case.now, case.name
    freeze(patch, case.now + timedelta(days=1))
    assert invoke(world.actor, title, True).archived_at == case.now, (case.name, "re-archiving must not move the stamp")
    assert invoke(world.actor, title, False).archived_at is None, case.name


def waiver(invoke, case, patch):
    from apps.makerspaces.models_guest_passes import GuestPass
    from apps.makerspaces.models_roles import MakerspaceWaiver
    world = mk_world(case)
    MakerspaceWaiver.objects.create(makerspace=world.space, body="Be safe", version="v1", is_active=True)
    row = fill(GuestPass, world.ctx, makerspace=world.space, status="issued")
    freeze(patch, case.now)
    out = invoke(world.actor, row)
    assert (out.waiver_accepted_at, out.waiver_version) == (case.now, "v1"), case.name


def audit_record(invoke, case, patch):
    from apps.audit.models import AuditLog, AuditMacKey
    from apps.makerspaces.migration_support import fixed_roles_audit
    world = mk_world(case)
    freeze_module(patch, fixed_roles_audit, case.now)
    models = {"audit.AuditLog": AuditLog, "audit.AuditMacKey": AuditMacKey}
    row = invoke(world.space.pk, "r32b.stamp", "makerspace", world.space.pk, models=models, alias="default", meta={})
    assert row.created_at == case.now, (case.name, row.created_at)


def purge(invoke, case, patch):
    from apps.makerspaces.models_profiles import PublicHandle, PublicHandleRedirect
    from apps.makerspaces.public_profile_handles import HANDLE_RELEASE_DELAY
    own, _ = tenants(mk_world(case))
    handle = "r32b-" + uuid4().hex[:10]
    PublicHandle.objects.create(user=own.member, handle=handle, changed_at=case.now - timedelta(days=60))
    freeze(patch, case.now)
    invoke(own.member)
    redirect = PublicHandleRedirect.objects.get(handle=handle)
    assert (redirect.released_at, redirect.expires_at) == (case.now, case.now + HANDLE_RELEASE_DELAY), case.name
    assert not PublicHandle.objects.filter(user=own.member).exists(), case.name


def signup(invoke, case, patch):
    from apps.accounts.models import User
    from apps.makerspaces.models_profiles import PublicHandle, PublicHandleRedirect
    from apps.makerspaces.public_profile_handles import HANDLE_COOLDOWN
    world = mk_world(case)
    previous = User.objects.create_user(username="r32b-" + uuid4().hex[:10], email=uuid4().hex[:10] + "@example.test")
    claimant = world.member
    name = "r32b-" + uuid4().hex[:10]
    freeze(patch, case.now)
    PublicHandleRedirect.objects.create(handle=name, user=previous, released_at=case.now - timedelta(days=30),
                                        expires_at=case.now + EDGE)
    with pytest.raises(ValidationError):
        invoke(claimant, name)  # one microsecond of reservation left: still taken
    PublicHandleRedirect.objects.filter(handle=name).update(expires_at=case.now)
    claim = invoke(claimant, name)  # reservation lapsed exactly now: free
    assert (claim.handle, claim.changed_at) == (name, case.now - HANDLE_COOLDOWN), case.name
    assert PublicHandle.objects.filter(user=claimant, handle=name).exists(), case.name


def default_handle(invoke, case, patch):
    from apps.accounts.models import User
    from apps.makerspaces.models_profiles import PublicHandleRedirect
    from apps.makerspaces.public_profile_handles import HANDLE_COOLDOWN
    world = mk_world(case)
    user = User.objects.create_user(username="r32d-" + uuid4().hex[:10], email=uuid4().hex[:10] + "@example.test")
    freeze(patch, case.now)
    PublicHandleRedirect.objects.create(handle="r32d-released-" + uuid4().hex[:6], user=user,
                                        released_at=case.now - timedelta(days=30), expires_at=case.now + EDGE)
    assert invoke(user) is None, case.name  # the person deliberately released a name that is still reserved
    PublicHandleRedirect.objects.filter(user=user).update(expires_at=case.now)
    claim = invoke(user)
    assert claim is not None and claim.changed_at == case.now - HANDLE_COOLDOWN, case.name


_P = "makerspaces.public_profile_handles"
_CASES = {
    key("admin_api.views_membership_plan_archive", "_set_archived"): archive,
    key("makerspaces.membership_titles", "set_archived"): title_archive,
    key("makerspaces.guest_pass_lifecycle", "stamp_waiver"): waiver,
    key("makerspaces.migration_support.fixed_roles_audit", "record"): audit_record,
    key("makerspaces.account_profile_purge", "purge_account_profile"): purge,
    key(_P, "claim_for_signup"): signup,
    key(_P, "claim_default_handle"): default_handle,
}
CASES = {name: callable_case(name, run) for name, run in _CASES.items()}
DATABASE_CASES = set(CASES)
