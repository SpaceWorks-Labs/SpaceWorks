"""UTC quota accounting is explicit in the shipped counter contracts.

These are operator accounting periods, not local opening/renewal days. Test
the actual helpers while the tenant's day/month differs from UTC, rather than
silently changing their policy as part of a test-only census.
"""
from datetime import datetime, timezone
from importlib import import_module

from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.scenarios_census_D04 import instant, key


def utc_month(case, patch, module_name):
    module = import_module("apps." + module_name)
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return case.now.astimezone(tz)
    patch.setattr(module, "datetime", Clock)
    expected = {
        "spring": "2024-03-01T00:00Z", "fall": "2024-11-01T00:00Z",
        "month_end": "2024-02-01T00:00Z", "leap_end": "2024-03-01T00:00Z",
        "year_end": "2025-01-01T00:00Z",
    }
    # Decision 581: zero input is a classification, never a skipped time proof.
    # An empty witness invokes the real zero-argument helper through the same
    # signature-binding probe driver used by argument-taking services.
    yield Probe(expected=instant(expected[case.name]), attributes={"tzinfo": timezone.utc})


def bind(module, name):
    def witnesses(case, patch):
        yield from utc_month(case, patch, module)
    return point_adapter(key(module, name), witnesses)


CASES = {
    key(module, name): bind(module, name) for module, name in (
        ("managed_hosting.extra_quota_counters", "month_start"),
        ("managed_hosting.space_quotas", "month_start"),
        ("managed_hosting.platform_limits", "_month_start"),
        ("managed_hosting.enforcement", "_month_start"),
    )
}
