"""Round 24A shard 15 (decisions 627, 760, 898): identity stamps and the staff session clock.

* ``services_social_identity.resolve_social_identity``  a new provider-verified account is stamped ``email_verified_at = now`` (the clock instant); an unverified claim stamps nothing
* ``transition_services.transition_walk_in_to_account``  every pre-transition revocation hook receives ONE ``transitioned_at`` equal to the clock instant
* ``staff_identity.require_staff_mfa``  the staff session ends AT ``staff_until`` (whole epoch seconds, ``now >= staff_until``), and a session minted before a staff role judges itself by
                                        ``auth_time + max_hours * 3600`` with the same inclusive edge
"""
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def social(invoke, case, patch):
    from apps.accounts.models import User
    from apps.accounts.models_social import SocialSurface
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        for verified in (True, False):
            email = f"{uuid4().hex[:10]}@example.test"
            user, outcome = invoke(provider="google", claims={"sub": "s-" + uuid4().hex, "email": email, "email_verified": verified}, surface=SocialSurface.MEMBER)
            assert outcome == "created", (case.name, at)
            assert User.objects.get(pk=user.pk).email_verified_at == (at if verified else None), (case.name, at, verified)


def walk_in_transition(invoke, case, patch):
    from apps.accounts import transition_services
    from apps.accounts.models import User
    seen = []
    patch.setitem(transition_services._REVOCATION_HOOKS, "census_clock", lambda user, at: seen.append(at))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        walk_in = User.objects.create_user(username="walk-" + uuid4().hex[:12], is_walk_in=True)
        walk_in.set_unusable_password()
        walk_in.save()
        freeze(patch, at)
        seen.clear()
        invoke(walk_in, actor=None)
        assert seen == [at], (case.name, at)  # one clock instant for every revocation hook
        assert not User.objects.get(pk=walk_in.pk).is_walk_in, (case.name, at)


def staff_mfa(invoke, case, patch):
    from rest_framework.exceptions import PermissionDenied
    from apps.accounts import staff_session_policy
    world = mk_world(case)
    user, epoch = world.member, int(case.bounds[1].timestamp())
    max_hours = staff_session_policy.limits(user)[0]
    clock = {}
    patch.setattr(staff_session_policy, "_now", lambda: clock["now"])
    for until_claims, until in (({"staff_until": epoch}, epoch), ({"auth_time": epoch - max_hours * 3600}, epoch)):
        for now, expired in ((until - 1, False), (until, True), (until + 1, True)):
            clock["now"] = now
            if expired:
                with pytest.raises(PermissionDenied) as error:
                    invoke(user, dict(until_claims))
                assert error.value.detail["code"] == "staff_session_expired", (case.name, until_claims, now)
            else:
                assert invoke(user, dict(until_claims)) is None, (case.name, until_claims, now)  # inclusive edge: ``now >= staff_until`` is over


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("accounts.services_social_identity", "resolve_social_identity", social),
    _case("accounts.transition_services", "transition_walk_in_to_account", walk_in_transition),
    _case("accounts.staff_identity", "require_staff_mfa", staff_mfa),
))
DATABASE_CASES = set(CASES)
