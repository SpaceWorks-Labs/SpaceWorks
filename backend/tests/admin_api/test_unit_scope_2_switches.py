"""unit-scope-2 F1 (decision 2252): staff limited to one unit switch no module or feature, their own limit least of all."""
import pytest
from django.urls import reverse
from rest_framework.exceptions import PermissionDenied

from apps.makerspaces.member_unit_scope import unit_paths_for
from apps.makerspaces.module_install import apply_profile, install_module, uninstall_module
from apps.makerspaces.module_profiles import MINIMAL
from apps.makerspaces.setup_settings import save_space
from tests.admin_api.test_member_scope_b15 import World
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _patch(world, person, **body):
    return authenticated_client(person).patch(
        reverse("admin-makerspace", args=[world.space.pk]), body, format="json")


def _remove(world, person, key, **body):
    """Switch one feature off as the settings screen does: with the version of the list it was read from."""
    version = authenticated_client(world.boss).get(reverse("admin-makerspace", args=[world.space.pk])).json()["features_version"]
    return _patch(world, person, enabled_features_remove=[key], expected_features_version=version, **body)


def _switches(world):
    world.space.refresh_from_db()
    return sorted(world.space.enabled_modules), sorted(world.space.enabled_features)


@pytest.mark.parametrize("key", ["membership.unit_scoped_staff", "membership.units"])
def test_a_limited_manager_cannot_switch_off_the_limit(key):
    world = World(f"us2-off-{key.rsplit('.', 1)[-1].replace('_', '-')}")
    before = _switches(world)
    response = _patch(world, world.lead, enabled_features_remove=[key])
    assert (response.status_code, response.json()["code"]) == (403, "unit_scope_forbids")
    response = _patch(world, world.lead, enabled_features=[item for item in before[1] if item != key])
    assert (response.status_code, response.json()["code"]) == (403, "unit_scope_forbids")
    assert _switches(world) == before
    assert unit_paths_for(world.lead, world.space.pk) == ["/IN/"]


def test_a_limited_manager_neither_uninstalls_nor_installs_a_module():
    world = World("us2-modules")
    client, before = authenticated_client(world.lead), _switches(world)
    off = reverse("admin-module-uninstall", args=[world.space.pk])
    for response in (client.post(off, {"key": "membership"}, format="json"), client.get(off, {"key": "membership"}),
                     client.post(reverse("admin-module-install", args=[world.space.pk]), {"key": "bookings"},
                                 format="json")):
        assert (response.status_code, response.json()["code"]) == (403, "unit_scope_forbids")
    assert _switches(world) == before


@pytest.mark.parametrize("change", [
    lambda world: uninstall_module(world.space, "membership", actor=world.lead),
    lambda world: install_module(world.space, "bookings", actor=world.lead),
    lambda world: apply_profile(world.space, MINIMAL, actor=world.lead),
    lambda world: save_space(world.lead, world.space, {"enabled_features": []}),
])
def test_every_writer_of_the_switches_asks_the_same_rule(change):
    world = World("us2-writers")
    world.space.enabled_modules = sorted(set(world.space.enabled_modules) - {"bookings"})
    world.space.save(update_fields=["enabled_modules"])
    before = _switches(world)
    with pytest.raises(PermissionDenied) as caught:
        change(world)
    assert caught.value.detail["code"] == "unit_scope_forbids"
    assert _switches(world) == before


def test_whole_space_staff_and_spaces_without_the_limit_switch_as_before():
    world = World("us2-boss")
    asked = _remove(world, world.boss, "membership.unit_scoped_staff")
    assert asked.status_code == 409, asked.data
    done = _remove(world, world.boss, "membership.unit_scoped_staff", confirm_staff_limits=True,
                   staff_limits_shown=asked.json()["staff_limits"])
    assert done.status_code == 200, done.data
    assert unit_paths_for(world.lead, world.space.pk) is None  # the limits are off for this space now
    assert _remove(world, world.lead, "membership.titles").status_code == 200
    off = reverse("admin-module-uninstall", args=[world.space.pk])
    assert authenticated_client(world.boss).post(off, {"key": "membership"}, format="json").status_code == 200
