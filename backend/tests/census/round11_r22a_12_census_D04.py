"""Round 22A shard 12 (decisions 627, 760, 898): managed hosting plan trials.

* ``managed_hosting.plans.assign``  a trial ends ``trial_days`` ELAPSED days (24 h multiples, not local calendar days) after the clock; zero days means no trial
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def assign(invoke, case, patch):
    from apps.accounts.models import User
    from apps.managed_hosting.models import HostingPlan
    patch.setattr(settings, "MANAGED_PLANS_ENABLED", True)
    name = "r22a-" + uuid4().hex[:10]
    root = User.objects.create_superuser(name, email=f"{name}@example.test", password="x" * 20)
    plan = fill(HostingPlan, {}, is_active=True, trial_days=14)
    end = case.bounds[1]
    for at in (end - EDGE, end):
        freeze(patch, at)
        for days, expected in ((None, 14), (30, 30), (0, 0)):
            space = mk_world(case).space
            row = invoke(root, space.pk, plan.pk, trial_days=days)
            want = at + timedelta(days=expected) if expected else None
            assert row.trial_ends_at == want, (case.name, at, days)  # elapsed 24 h multiples, never local calendar days


_K = key("managed_hosting.plans", "assign")
CASES = {_K: callable_case(_K, assign)}
DATABASE_CASES = {_K}
