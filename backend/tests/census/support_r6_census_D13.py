"""Round-6 shared support (additive): the audited settings writer for spaces not built by `world()`."""


def settings_client(space):
    """Attach the platform-superadmin settings client `set_feature`/`flip_module` expect, as `world()` does."""
    from apps.accounts.models import User
    from tests.modules.switch_matrix_object_helpers import client_for
    from tests.modules.test_module_contract_matrix import _actor
    if not User.objects.filter(username='d13-settings-root').exists():
        _actor('settings', 'root')
        User.objects.filter(username='contract-settings-root').update(username='d13-settings-root')
    space._d13_settings_client = client_for(User.objects.get(username='d13-settings-root'), space, False)
    return space
