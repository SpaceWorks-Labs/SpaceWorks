"""Round 11 round-8 shard 10 (decision 832): the renewal desk's attention window and the GitHub sync interval.

``liveness`` clock probes ``end - 1us`` / ``end`` / ``end + 1us`` of the New York scenario day; ``now`` is passed explicitly.

* ``membership_renewal_desk.latest_terms`` / ``worklist``  a member's latest term is on the desk when it ends within the window
  (``ends_at <= now + 30d``: stored at ``end + 30d``, ``due_lte``) and until it has been lapsed for ``LAPSED_DAYS``
  (``ends_at`` and grace end ``>= now - 60d``: stored at ``end - 60d``, ``live_gte``). The term's grace is pinned to its end
  (``grace_until``) so only the instant itself is under test
* ``github_contributions.due_for_sync``  a profile is due once ``now - github_synced_at >= 24h`` (no database: ``due_lte``)
"""
from datetime import timedelta
from types import SimpleNamespace

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r8_world_census_D04 import MODES, ZERO, liveness, term_of_new_member
from tests.census.scenarios_census_D04 import EDGE, key

WINDOW = timedelta(days=30)


def _ends_in_window(tenant, value):
    return term_of_new_member(tenant, value, ends=True, grace_until=value)


def _lapsed(tenant, value):
    return term_of_new_member(tenant, value, ends=True, grace_until=value)


def _desk(invoke, tenant, at, row):
    return invoke(tenant.space, now=at)


def _worklist(invoke, tenant, at, row):
    return {entry["term"].pk for entry in invoke(tenant.space, now=at)}


def _lapse_days():
    from apps.makerspaces.membership_renewal_desk import LAPSED_DAYS
    return timedelta(days=LAPSED_DAYS)


def _desk_checks():
    return ((_ends_in_window, "due_lte", -WINDOW), (_lapsed, "live_gte", _lapse_days))


CASES = {}
for _name, _call in (("latest_terms", _desk), ("worklist", _worklist)):
    _operation = key("makerspaces.membership_renewal_desk", _name)
    CASES[_operation] = liveness(_operation, _desk_checks(), _call, scoped=False)
DATABASE_CASES = set(CASES)


def _github_sync(operation):
    def exercise(invoke, case, patch):
        from datetime import timedelta
        from apps.makerspaces.github_contributions import SYNC_INTERVAL
        assert SYNC_INTERVAL == timedelta(days=1)  # the length itself: a changed number fails
        from apps.makerspaces import github_contributions as module
        from apps.makerspaces import profile_github
        interval = module.SYNC_INTERVAL
        patch.setattr(module, "is_configured", lambda: True)
        patch.setattr(profile_github, "linked_github_sub", lambda user_id: "sub")
        end = case.bounds[1]
        profile = SimpleNamespace(github_username="census", user_id=1, github_synced_at=end - interval)
        for at, due in zip((end - EDGE, end, end + EDGE), MODES["due_lte"], strict=True):
            assert invoke(profile, now=at) is due, (operation, case.name, at)
        assert invoke(SimpleNamespace(github_username="census", user_id=1, github_synced_at=None), now=end) is True
    return callable_case(operation, exercise)


_SYNC = key("makerspaces.github_contributions", "due_for_sync")
CASES[_SYNC] = _github_sync(_SYNC)
