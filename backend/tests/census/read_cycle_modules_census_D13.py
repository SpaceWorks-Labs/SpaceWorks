"""The module switches `reader_cycle` makes around one upstream: dependents off first, everything back after."""


def _uninstall_dependents(space, key):
    """Switch off every installed module that requires `key`, so uninstalling `key` itself is permitted."""
    from apps.accounts.models import User
    from apps.makerspaces.module_install import ModuleInstallError, uninstall_module
    from tests.modules.switch_matrix_helpers import dependents_closure
    actor = User.objects.get(username="d13-settings-root")
    pending = set(dependents_closure(key))
    while True:
        space.refresh_from_db()
        installed = sorted(pending & set(space.enabled_modules))
        if not installed:
            _drop_unsupported_features(space)
            return
        progressed = False
        for dependent in installed:
            try:
                uninstall_module(space, dependent, actor=actor)
                progressed = True
            except ModuleInstallError:
                continue
        assert progressed, (key, "dependents could not be uninstalled", installed)


def _drop_unsupported_features(space):
    """Drop every feature whose parent/required module is no longer installed, through the real settings writer."""
    from django.urls import reverse
    from apps.makerspaces.capability_validation import prune_features
    space.refresh_from_db()
    kept, dropped = prune_features(sorted(space.enabled_features or []), sorted(space.enabled_modules))
    if not dropped:
        return
    response = space._d13_settings_client.patch(
        reverse("admin-makerspace", args=[space.pk]), {"enabled_features": sorted(kept)}, format="json")
    assert response.status_code == 200, (response.status_code, getattr(response, "data", None))
    space.refresh_from_db()


def _reinstall_modules(space, modules):
    """Restore the modules the cycle uninstalled (dependents of the upstream), before their features return."""
    from apps.accounts.models import User
    from apps.makerspaces.module_install import install_module
    actor = User.objects.get(username="d13-settings-root")
    space.refresh_from_db()
    for key in sorted(set(modules) - set(space.enabled_modules)):
        install_module(space, key, actor=actor)
        space.refresh_from_db()
    assert set(modules) <= set(space.enabled_modules), (sorted(set(modules) - set(space.enabled_modules)),)
