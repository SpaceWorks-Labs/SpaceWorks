"""Decision 1543: an object's `slug` in the path never makes a native staff route look tenant-addressed."""
from types import SimpleNamespace

import pytest

from apps.makerspaces.origin_scope_concealment import is_object_addressed

pytestmark = pytest.mark.area_tenancy


def _request(**kwargs):
    return SimpleNamespace(resolver_match=SimpleNamespace(kwargs=kwargs))


@pytest.mark.parametrize("kwargs", [
    {"pk": 7, "slug": "keynote"},            # admin-series-website-delay / admin-event-website-delay
    {"pk": 7, "family_slug": "inter", "weight": 400},  # admin-card-design-font-file
    {"pk": 7},
])
def test_object_ids_and_object_slugs_are_object_addressed(kwargs):
    assert is_object_addressed(_request(**kwargs)) is True


@pytest.mark.parametrize("kwargs", [
    {"makerspace_id": 3},
    {"makerspace_id": 3, "slug": "privacy"},  # admin-makerspace-legal-page names its tenant by id
    {"makerspace_slug": "lab", "pk": 7},
])
def test_a_makerspace_kwarg_keeps_the_visible_mismatch_wording(kwargs):
    assert is_object_addressed(_request(**kwargs)) is False


def test_no_path_kwargs_is_not_object_addressed():
    assert is_object_addressed(_request()) is False
