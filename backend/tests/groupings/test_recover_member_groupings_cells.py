"""RECOVER-MEMBER (decision 1217): roles and tenancy of the grouping archive/restore/create routes and smart-group create.

Every cell names its route through `reverse`, so the citation check sees it. Tenancy follows rule 1215: the home
object answers the home manager with a non-404 (the control), and a foreign actor gets the identical 404 for the home
object and for an id that does not exist.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.groupings.models import GroupingDimension, GroupingValue, SmartGroup
from tests.accounts.account_factories import make_staff
from tests.groupings.test_groupings_api import url, world  # noqa: F401
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]
MISSING = 2_147_000_000


def _objects(client, space):
    dim = client.post(url("admin-grouping-dimensions", space), {"name": "Zone", "kind": "tree"}, format="json").data["id"]
    value = client.post(url("admin-grouping-value-create", space, pk=dim), {"name": "North"}, format="json").data["id"]
    return dim, value


def _calls(dim, value):
    return [("admin-grouping-dimension-archive", dim, {}), ("admin-grouping-dimension-restore", dim, {}),
            ("admin-grouping-value-archive", value, {}), ("admin-grouping-value-restore", value, {}),
            ("admin-grouping-value-create", dim, {"name": "East"})]


def test_grouping_structure_routes_refuse_staff_without_the_action_403_and_anonymous_401_and_change_nothing(world):  # noqa: F811
    space, _admin, client = world
    dim, value = _objects(client, space)
    reader = authenticated_client(make_staff(space, username="rm-grp-reader", role_slug="inventory_manager"))
    for name, pk, body in _calls(dim, value):
        assert reader.post(url(name, space, pk=pk), body, format="json").status_code == 403, name
        assert APIClient().post(url(name, space, pk=pk), body, format="json").status_code == 401, name
    assert GroupingDimension.objects.get(pk=dim).archived_at is None
    assert GroupingValue.objects.get(pk=value).archived_at is None
    assert GroupingValue.objects.filter(dimension_id=dim).count() == 1


def test_grouping_structure_routes_hide_foreign_ids_as_the_same_404_as_a_missing_id(world):  # noqa: F811
    space, _admin, client = world
    dim, value = _objects(client, space)
    other = live_space("rm-grp-foreign", MODULE_KEYS)
    foreign = authenticated_client(make_staff(other, username="rm-grp-foreign-manager"))
    for name, pk, body in _calls(dim, value):
        theirs = foreign.post(url(name, space, pk=pk), body, format="json")
        missing = foreign.post(url(name, space, pk=MISSING), body, format="json")
        assert theirs.status_code == missing.status_code == 404, name
        assert theirs.json() == missing.json(), name
        # The id addressed through the caller's OWN space reads exactly like an id that does not exist there.
        own_space = foreign.post(url(name, other, pk=pk), body, format="json")
        own_missing = foreign.post(url(name, other, pk=MISSING), body, format="json")
        assert own_space.status_code == own_missing.status_code == 404, name
        assert own_space.json() == own_missing.json(), name
    assert GroupingDimension.objects.get(pk=dim).archived_at is None
    assert GroupingValue.objects.get(pk=value).archived_at is None
    # Home control: the same calls by the home manager are not 404.
    assert client.post(url("admin-grouping-value-archive", space, pk=value)).status_code == 200
    assert client.post(url("admin-grouping-value-restore", space, pk=value)).status_code == 200
    assert client.post(url("admin-grouping-dimension-archive", space, pk=dim)).status_code == 200
    assert client.post(url("admin-grouping-dimension-restore", space, pk=dim)).status_code == 200
    assert client.post(url("admin-grouping-value-create", space, pk=dim), {"name": "East"}, format="json").status_code == 201


def test_smart_group_create_hides_a_foreign_space_as_the_same_404_as_a_missing_space(world):  # noqa: F811
    space, _admin, client = world
    other = live_space("rm-grp-smart-foreign", MODULE_KEYS)
    foreign = authenticated_client(make_staff(other, username="rm-grp-smart-manager"))
    body = {"name": "Everyone", "definition": {"all": []}}
    theirs = foreign.post(url("admin-smart-groups", space), body, format="json")
    missing = foreign.post(reverse("admin-smart-groups", kwargs={"makerspace_id": MISSING}), body, format="json")
    assert theirs.status_code == missing.status_code == 404
    assert theirs.json() == missing.json()
    assert not SmartGroup.objects.filter(makerspace=space).exists()
    assert client.post(url("admin-smart-groups", space), body, format="json").status_code == 201  # home control
