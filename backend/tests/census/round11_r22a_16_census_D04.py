"""Round 22A shard 16 (decisions 627, 760, 898): personal access token last-used refresh.

* ``person_auth.PersonalAccessTokenAuthentication.authenticate``  ``last_used_at`` is refreshed only when the stored value is MORE than 60 elapsed seconds old (strict:
  exactly 60 s keeps it); the refreshed value is the request clock
"""
from datetime import timedelta

from django.urls import resolve

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

MINUTE = timedelta(seconds=60)
ROUTE = "/api/v1/member/organizations/"


def authenticate(invoke, case, patch):
    from rest_framework.request import Request
    from rest_framework.test import APIRequestFactory
    from apps.apiclients.models_tokens import PersonalAccessToken
    from apps.apiclients.person_auth import PersonalAccessTokenAuthentication
    end = case.bounds[1]
    world = mk_world(case)
    row, raw = PersonalAccessToken.issue(user=world.member, name="census", scopes=["account:read"], makerspace=None, days=365, mfa_claims={})
    stamp(row, last_used_at=end - MINUTE)
    for at, refreshed in zip((end - EDGE, end, end + EDGE), (False, False, True), strict=True):
        freeze(patch, at)
        request = Request(APIRequestFactory().get(ROUTE, HTTP_AUTHORIZATION="Bearer " + raw))
        request.resolver_match = resolve(ROUTE)  # a real member-only route, so the real admission runs
        user, credential = invoke(PersonalAccessTokenAuthentication(), request)
        assert user.pk == world.member.pk and credential.pk == row.pk, (case.name, at)
        assert PersonalAccessToken.objects.get(pk=row.pk).last_used_at == (at if refreshed else end - MINUTE), (case.name, at)


_K = key("apiclients.person_auth", "PersonalAccessTokenAuthentication.authenticate")
CASES = {_K: callable_case(_K, authenticate)}
DATABASE_CASES = {_K}
