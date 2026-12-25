"""screens-04-r2 F1 (decision 2200): every way to switch off a limit on staff is confirmed first and names who gains access."""
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.makerspaces import staff_limit_release as release
from apps.makerspaces.module_install import uninstall_module
from tests.admin_api.test_member_scope_b15 import World
from tests.return_helpers import authenticated_client

UNITS = ["membership.units", "membership.unit_scoped_staff"]
GROUPINGS = ["membership.groupings", "membership.grouping_scoped_staff"]
EVERY = UNITS + GROUPINGS


@pytest.fixture
def people(monkeypatch):
    names = {"units": ["Asha"], "groupings": ["Ravi"]}
    monkeypatch.setattr(release, "_limited", lambda _space, kinds: sorted(n for k in kinds for n in names[k]))


@pytest.mark.parametrize("modules, features, named", (
    (["membership"], UNITS + GROUPINGS[:1], ["Ravi"]),
    (["membership"], GROUPINGS + UNITS[1:], ["Asha"]),
    (["membership"], [], ["Asha", "Ravi"]),
    ([], EVERY, ["Asha", "Ravi"]),
))
def test_each_switch_that_lifts_a_limit_is_refused_with_the_names(people, modules, features, named):
    space = SimpleNamespace(pk=1, enabled_modules=["membership"], enabled_features=EVERY)
    with pytest.raises(release.StaffLimitsConfirmationRequired) as caught:
        release.require_staff_limits_confirmed(space, modules, features)
    detail = caught.value.detail
    assert (caught.value.status_code, detail["code"], detail["count"], detail["staff"]) == (
        409, "staff_limits_confirmation_required", len(named), named)
    assert all(name in detail["detail"] for name in named)
    release.require_staff_limits_confirmed(space, modules, features, True)
    with release.staff_limits_confirmed():
        release.require_staff_limits_confirmed(space, modules, features)
    # screens-04-r3 F3: an answer to other names than those of now is no answer.
    now = detail["staff_limits"]
    assert now == {kind: [name] for kind, name in (("groupings", "Ravi"), ("units", "Asha")) if name in named}
    release.require_staff_limits_confirmed(space, modules, features, now)
    for shown in ({}, {kind: [] for kind in now}, {kind: ["Mina"] for kind in now}, {kind: [*names, "Mina"] for kind, names in now.items()}):
        with release.staff_limits_confirmed(shown), pytest.raises(release.StaffLimitsConfirmationRequired):
            release.require_staff_limits_confirmed(space, modules, features)
    with release.staff_limits_confirmed(False), pytest.raises(release.StaffLimitsConfirmationRequired):
        release.require_staff_limits_confirmed(space, modules, features)


def test_a_change_that_lifts_nothing_needs_no_confirmation(people):
    on = SimpleNamespace(pk=1, enabled_modules=["membership"], enabled_features=EVERY)
    release.require_staff_limits_confirmed(on, ["membership", "events"], [*EVERY, "membership.titles"])
    # Half a pair confines nobody, so switching the other half off lifts nothing.
    half = SimpleNamespace(pk=1, enabled_modules=["membership"], enabled_features=UNITS[:1])
    release.require_staff_limits_confirmed(half, ["membership"], [])


@pytest.mark.parametrize("limited_by", ("units", "groupings"))
def test_an_unrelated_organization_grant_shows_a_limited_reader_no_names(people, monkeypatch, limited_by):
    """Asked without an action, the limits look lifted by any organization grant; only the settings grant may count."""
    space = SimpleNamespace(pk=1, enabled_modules=["membership"], enabled_features=EVERY)
    granted = {"view_events"}

    def limit(kind):
        def paths(_reader, _space_id, action=None):
            if kind != limited_by or action is None or str(action) in granted:
                return None
            return ["1."]
        return paths
    monkeypatch.setattr("apps.makerspaces.member_unit_scope.unit_paths_for", limit("units"))
    monkeypatch.setattr("apps.groupings.scope.rules_for", limit("groupings"))
    assert release.limited_staff_names(space, object()) == {"units": [], "groupings": []}
    granted.add(str(release_action()))
    assert release.limited_staff_names(space, object()) == {"units": ["Asha"], "groupings": ["Ravi"]}


def release_action():
    from apps.accounts import rbac
    return rbac.Action.MANAGE_MAKERSPACE


def _on(world):
    world.space.refresh_from_db()
    return "membership" in world.space.enabled_modules and set(UNITS) <= set(world.space.enabled_features)


def _refused(response, world):
    body = response.json()
    assert (response.status_code, body["code"], body["count"]) == (409, "staff_limits_confirmation_required", 1)
    assert body["staff"] and _on(world)


@pytest.mark.parametrize("body, answer", (
    ({}, False), ({"staff_limits_shown": {"units": ["Asha"]}}, False), ({"confirm_staff_limits": True}, {}),
    ({"confirm_staff_limits": True, "staff_limits_shown": {"units": ["Asha "]}}, {"units": ["Asha "]}),
))
def test_the_api_confirms_only_the_names_that_were_shown(body, answer):
    from apps.admin_api.serializers_staff_limits import agreed
    from apps.admin_api.views_modules import ModuleUninstallSerializer
    serializer = ModuleUninstallSerializer(data={"key": "membership", **body})
    serializer.is_valid(raise_exception=True)
    given = agreed(serializer.validated_data)
    assert given == answer and type(given) is type(answer)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("key", UNITS)
def test_the_settings_patch_asks_first(key):
    world = World(f"s04r2-patch-{len(key)}")
    client, path = authenticated_client(world.boss), reverse("admin-makerspace", args=[world.space.pk])
    left = [item for item in world.space.enabled_features if item not in (key, UNITS[1])]
    asked = client.patch(path, {"enabled_features": left}, format="json")
    _refused(asked, world)
    # Someone was limited after the question: the person agreed to nobody (screens-04-r3 F3).
    _refused(client.patch(path, {"enabled_features": left, "confirm_staff_limits": True, "staff_limits_shown": {"units": []}}, format="json"), world)
    assert client.patch(path, {"enabled_features": left, "confirm_staff_limits": True, "staff_limits_shown": asked.json()["staff_limits"]},
                        format="json").status_code == 200
    assert not _on(world)


@pytest.mark.django_db(transaction=True)
def test_uninstalling_membership_asks_first_and_the_modules_list_names_them():
    world = World("s04r2-module")
    client = authenticated_client(world.boss)
    listed = reverse("admin-module-groups", args=[world.space.pk])
    assert len(client.get(listed).json()["limited_staff"]["units"]) == 1
    assert authenticated_client(world.lead).get(listed).json()["limited_staff"] == {"units": [], "groupings": []}
    off = reverse("admin-module-uninstall", args=[world.space.pk])
    asked = client.post(off, {"key": "membership"}, format="json")
    _refused(asked, world)
    _refused(client.post(off, {"key": "membership", "confirm_staff_limits": True}, format="json"), world)
    assert client.post(off, {"key": "membership", "confirm_staff_limits": True, "staff_limits_shown": asked.json()["staff_limits"]},
                       format="json").status_code == 200
    assert not _on(world)


@pytest.mark.django_db(transaction=True)
def test_the_service_and_the_server_command_ask_first():
    world = World("s04r2-command")
    with pytest.raises(release.StaffLimitsConfirmationRequired):
        uninstall_module(world.space, "membership", actor=world.boss)
    with pytest.raises(CommandError, match="--confirm-staff-limits"):
        call_command("uninstall_module", "membership", makerspace=world.space.slug, stdout=StringIO())
    assert _on(world)
    call_command("uninstall_module", "membership", makerspace=world.space.slug, confirm_staff_limits=True, stdout=StringIO())
    assert not _on(world)


@pytest.mark.django_db(transaction=True)
def test_the_control_form_asks_first():
    from apps.makerspaces.admin_capabilities import MakerspaceAdminForm
    world = World("s04r2-control")
    form = MakerspaceAdminForm(instance=world.space)
    assert "confirm_staff_limits" in form.fields
    kept = [value for value in form.initial["capabilities"] if value.removeprefix("feature:") not in UNITS]
    for confirmed in (False, True):
        world.space.refresh_from_db()
        form = MakerspaceAdminForm({"capabilities": kept, **({"confirm_staff_limits": "on"} if confirmed else {})},
                                   instance=world.space)
        form.is_valid()
        assert ("confirm_staff_limits" in form.errors) is not confirmed
