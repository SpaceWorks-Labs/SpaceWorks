"""D13 declared links, both directions: registry `requires_modules` and cross-module capability requirements.

requires (module D needs module U):
  installing D pulls U in; U cannot be switched off under D (exact service refusal); D off leaves U on and
  serving; D back on is served again.
capability (feature F needs module or feature U owned elsewhere):
  U off -> F reads off live, the uninstall prunes F and names it in its one switch audit, and F cannot be
  re-enabled without U (exact validation message); F off -> U untouched and serving; U back on -> F stays
  off (decided: `module_install._tracking_defaults` re-adds only default-on `charges.*` keys) until the
  operator re-enables it, which then validates and reads on.
"""
from copy import copy

import pytest
from django.core.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.makerspaces.capabilities import FEATURES
from apps.makerspaces.capability_eligibility import configuration_feature_enabled
from apps.makerspaces.capability_validation import required_feature_closure, validate_capabilities
from apps.makerspaces.module_install import ModuleInstallError, install_module, uninstall_module
from apps.makerspaces.platform import module_enabled
from tests.census.link_table_census_D13 import CAPABILITY_LINKS, REQUIRES_LINKS
from tests.census.switches_census_D13 import (
    CORE, SWITCH_AUDIT, Observer, flip_module, set_feature, world,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract]


def _slug(*parts):
    return "d13d-" + "-".join(parts).replace(".", "-").replace("_", "-").replace(":", "-")


@pytest.mark.parametrize("link", REQUIRES_LINKS, ids=lambda link: f"{link[1]}>{link[2]}")
def test_required_module_link_both_directions(link):
    _, dependent, required = link
    space = world(_slug(dependent, required), set())
    observer = Observer()
    assert module_enabled(space, required) is False

    assert sorted(install_module(space, dependent)) == sorted({dependent, required})
    space.refresh_from_db()
    observer.assert_served(space, dependent, "on")
    observer.assert_served(space, required, "on")

    with pytest.raises(ModuleInstallError) as refusal:
        uninstall_module(space, required)
    assert str(refusal.value) == f"{required} is required by {dependent}. Uninstall those first."
    space.refresh_from_db()
    assert module_enabled(space, required) and module_enabled(space, dependent)

    flip_module(space, dependent, on=False)
    observer.assert_refused(space, dependent, "dependent-off")
    assert module_enabled(space, required) is True
    observer.assert_served(space, required, "dependent-off")

    flip_module(space, dependent, on=True)
    observer.assert_served(space, dependent, "restored")


def _features(space):
    space.refresh_from_db()
    return set(space.enabled_features or [])


def _module_upstream(space, feature, upstream, observer):
    if upstream in CORE:
        pytest.fail(f"{feature} declares a core module {upstream}: a requirement that can never be off")
    parent = FEATURES[feature].parent_module
    mirror = copy(space)
    mirror.enabled_modules = sorted(set(space.enabled_modules) - {upstream})
    assert configuration_feature_enabled(mirror, feature) is False, "F must read off live without U"

    flip_module(space, upstream, on=False)
    audit = AuditLog.objects.filter(makerspace=space, action=SWITCH_AUDIT).order_by("-pk").first()
    assert feature in audit.meta["features_dropped_with_modules"]
    assert feature not in _features(space)
    if parent and parent not in CORE:
        assert module_enabled(space, parent) is True, "pruning F must not switch off its own parent module"
    features = _features(space) | {feature}
    # The uninstall also pruned F's own prerequisite capabilities that needed U; the refusal names them all.
    missing = [upstream, *(required for required in FEATURES[feature].requires_features
                           if required not in features or required_feature_closure({required}) - features)]
    with pytest.raises(ValidationError) as refusal:
        validate_capabilities(space.enabled_modules, sorted(features))
    assert f"{feature} requires {', '.join(missing)} to be enabled." in refusal.value.message_dict["enabled_features"]

    flip_module(space, upstream, on=True)
    restored_by_default = feature.startswith("charges.") and FEATURES[feature].default_enabled
    assert (feature in _features(space)) is restored_by_default
    observer.assert_served(space, upstream, "upstream-restored")


def _feature_upstream(space, feature, upstream):
    required = upstream.split(":", 1)[1]
    mirror = copy(space)
    mirror.enabled_features = sorted(_features(space) - {required})
    assert configuration_feature_enabled(mirror, feature) is False, "F must read off live without U"
    if FEATURES[feature].default_enabled:
        # Decided (`prune_features`): a default-on child stays stored but dormant until its parent is on.
        validate_capabilities(space.enabled_modules, mirror.enabled_features,
                              dormant_defaults=mirror.enabled_features)
    else:
        with pytest.raises(ValidationError) as refusal:
            validate_capabilities(space.enabled_modules, mirror.enabled_features)
        assert f"{feature} requires {required} to be enabled." in refusal.value.message_dict["enabled_features"]
    # The copy above checks validation only. Exercise the real authorized writer too.
    set_feature(space, required, on=False)
    assert configuration_feature_enabled(space, feature) is False
    assert configuration_feature_enabled(space, required) is False
    set_feature(space, required, on=True)
    if not FEATURES[feature].default_enabled:
        assert configuration_feature_enabled(space, feature) is False
        set_feature(space, feature, on=True)
    assert configuration_feature_enabled(space, feature) is True


@pytest.mark.parametrize("link", CAPABILITY_LINKS, ids=lambda link: f"{link[1]}>{link[2]}")
def test_capability_link_both_directions(link):
    _, feature, upstream = link
    space = world(_slug(feature, upstream)[:50], set(), features={feature})
    observer = Observer()
    assert feature in _features(space)
    assert configuration_feature_enabled(space, feature) is True

    # Downstream off first: switching F off leaves its upstream exactly as it was.
    set_feature(space, feature, on=False)
    if upstream.startswith("feature:"):
        assert configuration_feature_enabled(space, upstream.split(":", 1)[1]) is True
    else:
        assert module_enabled(space, upstream) is True
        observer.assert_served(space, upstream, "feature-off")
    set_feature(space, feature, on=True)
    assert configuration_feature_enabled(space, feature) is True

    if upstream.startswith("feature:"):
        _feature_upstream(space, feature, upstream)
        return
    _module_upstream(space, feature, upstream, observer)
    set_feature(space, feature, on=True)
    assert configuration_feature_enabled(space, feature) is True
