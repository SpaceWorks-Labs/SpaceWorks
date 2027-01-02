"""aud-security-3 (settled, PS H5): the profile's sub-pages carry the card's lookup budgets (no database)."""
from types import SimpleNamespace

import pytest

from apps.makerspaces import profile_github_views, public_profile_views, throttles

VIEWS = [public_profile_views.PublicProfileActivityView, public_profile_views.PublicProfileEventsView,
         public_profile_views.PublicProfileProjectsView, profile_github_views.PublicProfileGitHubView]


@pytest.mark.parametrize("view", VIEWS)
def test_every_profile_section_carries_the_lookup_budgets(view):
    assert {"profile_lookup", "profile_lookup_daily"} <= {getattr(row, "scope", "") for row in view.throttle_classes}


def test_the_budget_is_counted_per_account_and_per_section():
    ada, bob = (SimpleNamespace(is_authenticated=True, pk=pk) for pk in (1, 2))
    activity, events = VIEWS[0](), VIEWS[1]()

    def keys(user, view):
        return [row().get_cache_key(SimpleNamespace(user=user, META={}), view)
                for row in throttles.PROFILE_SECTION_THROTTLES]

    assert None not in keys(ada, activity) and len(set(keys(ada, activity))) == 2
    assert not set(keys(ada, activity)) & (set(keys(bob, activity)) | set(keys(ada, events)))
