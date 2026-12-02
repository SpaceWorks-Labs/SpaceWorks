"""D13 additional independence/retention checks; these are NOT actual-reader proofs.

For a link "app A reads upstream U" (U a module or a capability owned by another app), on one tenant:

1. on: U reads on; A's own optional modules serve their primary surface; U's surface serves.
2. U off (the real switch: `uninstall_module`, the capability key, or the Inventory master for an
   Inventory-only core key): U reads off and its surface refuses with the typed 404; A's own surfaces still
   serve (a switched-off upstream degrades the downstream, it never takes it down) - except the decided
   Inventory master cascade (decision 254).
3. U on again: served again. Neither flip writes or deletes a row of U's app (data kept).
4. each of A's own modules off: A's surface refuses typed, U is untouched (still on, still served, its app
   rows unchanged) - unless U is a capability that itself requires A's module, which the uninstall prunes
   (decided) and which stays off until re-enabled; then on again. A switch the registry forbids (declared dependency, core module) must be
   refused with the exact service message - that refusal is the decided contract for the pair.
"""
import pytest

from apps.makerspaces.capabilities import FEATURES
from apps.makerspaces.capability_validation import feature_required_modules, required_feature_closure
from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES
from apps.makerspaces.module_install import ModuleInstallError, uninstall_module
from apps.makerspaces.module_registry import core_module_keys, dependents_of
from tests.census.link_table_census_D13 import GENERIC_GATE_LINKS
from tests.census.links_census_D13 import home_modules, upstream_module
from tests.census.switches_census_D13 import (
    Observer, app_rows, flip_module, owner_app, set_feature, upstream_is_on, upstream_switch, world,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract]
CORE = frozenset(core_module_keys())


def _installed(space):
    space.refresh_from_db()
    return set(space.enabled_modules or [])


def _refused_by_registry(space, key):
    """The exact decided refusal when the registry forbids switching `key` off, else None."""
    if key in CORE:
        message = f"{key} is a core module and cannot be uninstalled."
    else:
        blockers = dependents_of(key, _installed(space) - {key})
        if not blockers:
            return None
        message = f"{key} is required by {', '.join(blockers)}. Uninstall those first."
    with pytest.raises(ModuleInstallError) as refusal:
        uninstall_module(space, key)
    assert str(refusal.value) == message
    assert key in _installed(space)
    return message


def _master_cascade(upstream_key, module):
    return upstream_key == "loans.enabled" and module in INVENTORY_ONLY_MODULES


def _upstream_off_phase(space, observer, upstream, homes):
    kind, key = upstream_switch(upstream)
    module = upstream_module(upstream)
    owner = owner_app(upstream)
    if kind == "none":
        assert _refused_by_registry(space, upstream) is not None
        assert upstream_is_on(space, upstream)
        return
    if kind == "module" and _refused_by_registry(space, key) is not None:
        return
    before = app_rows(owner, space=space)
    if kind == "module":
        flip_module(space, key, on=False)
    else:
        set_feature(space, key, on=False)
    assert app_rows(owner, space=space) == before, f"switching {upstream} off changed {owner} rows"
    assert upstream_is_on(space, upstream) is False
    if kind == "module":
        observer.assert_refused(space, key, "upstream-off")
    for home in homes:
        if _master_cascade(key, home):
            observer.assert_refused(space, home, "inventory-master-off")
        else:
            disabled = {upstream} if kind == "module" else (
                set(INVENTORY_ONLY_MODULES) if key == "loans.enabled" else set())
            observer.assert_expected(space, home, f"{upstream}-off", disabled_sources=disabled)
    before = app_rows(owner, space=space)
    if kind == "module":
        flip_module(space, key, on=True)
    else:
        set_feature(space, key, on=True)
    assert upstream_is_on(space, upstream) is True
    assert app_rows(owner, space=space) == before, f"switching {upstream} back on changed {owner} rows"
    if module and module not in CORE:
        observer.assert_served(space, module, "upstream-restored")


def _pruned_with(upstream, home):
    """Decided prune: a capability that itself requires the downstream module goes with it."""
    kind, key = upstream_switch(upstream)
    return kind == "feature" and home in {m for f in required_feature_closure({key})
                                          for m in feature_required_modules(f)}


def _downstream_off_phase(space, observer, upstream, homes):
    kind, key = upstream_switch(upstream)
    module = upstream_module(upstream)
    owner = owner_app(upstream)
    for home in homes:
        if _refused_by_registry(space, home) is not None:
            continue
        before = app_rows(owner, space=space)
        flip_module(space, home, on=False)
        assert app_rows(owner, space=space) == before, f"switching {home} off changed {owner} rows"
        observer.assert_refused(space, home, "downstream-off")
        pruned = _pruned_with(upstream, home)
        assert upstream_is_on(space, upstream) is (not pruned), f"{home} off: {upstream} state"
        if module and module not in CORE and module != home:
            observer.assert_served(space, module, f"{home}-off")
        flip_module(space, home, on=True)
        observer.assert_served(space, home, "downstream-restored")
        if pruned:
            # Decided (`module_install._tracking_defaults`): only default-on charges.* keys come back.
            assert upstream_is_on(space, upstream) is (key.startswith("charges.") and FEATURES[key].default_enabled)
            set_feature(space, key, on=True)
        assert upstream_is_on(space, upstream) is True


@pytest.mark.parametrize("link", GENERIC_GATE_LINKS, ids=lambda link: f"{link[1]}>{link[2]}")
def test_gate_link_both_directions_and_restore(link):
    _, app, upstream = link
    homes = home_modules(app)
    kind, key = upstream_switch(upstream)
    module = upstream_module(upstream)
    modules = set(homes) | ({module} if module else set())
    space = world(f"d13g-{app}-{upstream}".replace(":", "-").replace(".", "-").replace("_", "-"),
                  modules, features={key} if kind == "feature" else ())
    observer = Observer()

    assert upstream_is_on(space, upstream) is True
    for home in homes:
        observer.assert_served(space, home, "on")
    if module and module not in CORE:
        observer.assert_served(space, module, "on")

    _upstream_off_phase(space, observer, upstream, homes)
    _downstream_off_phase(space, observer, upstream, homes)
