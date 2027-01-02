"""D04 UTC credential-minute buckets and persisted activity timestamps (decision 1396)."""
from datetime import UTC, datetime, timedelta

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import key


def token_for(world):
    from apps.apiclients.models_tokens import PersonalAccessToken

    row, _ = PersonalAccessToken.issue(user=world.actor, name="Census", scopes=["account:read"],
                                       makerspace=None, days=365, mfa_claims={})
    return row


def budget_key(invoke, case, patch):
    world = seed_world(case.now)
    row = token_for(world)
    credential = f"pat:{row.pk}"
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    minute = (case.bounds[1] - epoch) // timedelta(minutes=1)
    for at, bucket in zip(edges(case), (minute - 1, minute, minute), strict=True):
        freeze(patch, at)
        assert invoke(credential) == f"person-credential:{credential}:{bucket}", at


def record_activity(invoke, case, patch):
    row = token_for(seed_world(case.now))
    untouched = token_for(seed_world(case.now))
    end = case.bounds[1]
    previous = end - timedelta(seconds=60)
    type(row).objects.filter(pk=row.pk).update(last_used_at=previous)
    for at, expected in zip(edges(case), (previous, previous, end + timedelta(microseconds=1)), strict=True):
        freeze(patch, at)
        row.refresh_from_db()
        invoke(row)
        row.refresh_from_db()
        untouched.refresh_from_db()
        assert (row.last_used_at, untouched.last_used_at) == (expected, None), at

    freeze(patch, end)
    invoke(untouched)
    untouched.refresh_from_db()
    assert untouched.last_used_at == end


_WITNESSES = (
    ("_budget_key", budget_key),
    ("PersonalAccessTokenAuthentication._record_activity", record_activity),
)
CASES = {key("apiclients.person_auth", name): callable_case(key("apiclients.person_auth", name), witness)
         for name, witness in _WITNESSES}
DATABASE_CASES = set(CASES)
