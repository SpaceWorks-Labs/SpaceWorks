"""Child-process contract for the setup-areas and admin-capabilities writers (round 8, group 1).

Booted by `test_connections_census_D13_r8_deployment.py` with a real `TOMBSTONED_APPS`. Expected outcomes
come from the boot configuration (the `available` set derived from the registry's app labels), never from
`module_available`. Both writers run in a rolled-back transaction.
"""
import json
import sys
from copy import copy

from tests.census.deployment_writers_census_D13 import attempt


def main():
    configuration = json.load(sys.stdin)
    from django.conf import settings
    settings.DATABASES = {'default': configuration['database']}
    settings.TOMBSTONED_APPS = frozenset(configuration['tombstones'])
    settings.SPACEWORKS_EDITION = 'makerspace'
    import django
    django.setup()
    from django import forms
    from apps.accounts.models import User
    from apps.makerspaces.admin_capabilities import MakerspaceAdminForm
    from apps.makerspaces.admin_capability_completion import complete_selection
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.module_install import ModuleInstallError
    from apps.makerspaces.module_registry import BY_KEY, core_module_keys
    from apps.makerspaces.servability import servable_queryset
    from apps.makerspaces.setup_area_application import apply_areas
    from apps.makerspaces.setup_areas import AREAS
    from tests.census.deployment_seeds_census_D13 import apply_areas_keys, form_seed
    from tests.census.read_sites_census_D13 import observed

    space = servable_queryset(Makerspace.objects.filter(pk=configuration['space_id'])).get()
    root = User.objects.get(username='d13-settings-root')
    tombstones = set(configuration['tombstones'])
    available = {key for key, row in BY_KEY.items() if row.app_label not in tombstones}
    wanted = apply_areas_keys()
    core = sorted(core_module_keys())
    keys = sorted({key for _, _, key in configuration['sites']})

    def apply_everything():
        def call():
            try:
                apply_areas(root, copy(space), {'areas': sorted(AREAS), 'settings': {}})
            except ModuleInstallError as exc:
                return ('refused', str(exc))
            return ('applied', None)
        return attempt(call)

    def form_for(key):
        seed = form_seed(key)
        instance = copy(space)
        instance.enabled_modules, instance.enabled_features = list(core), []
        form = MakerspaceAdminForm(instance=instance)
        form.cleaned_data = {'capabilities': [f'{seed[0]}:{seed[1]}']}
        added = complete_selection(core, [seed[1]] if seed[0] == 'module' else [],
                                   [seed[1]] if seed[0] == 'feature' else [], []).added
        assert key in added, (key, seed, added)
        # `added` carries capability keys too; only a registered module key has an owning app that can be removed.
        missing = [k for k in added if k in BY_KEY and k not in available]

        def call():
            try:
                form.clean_capabilities()
            except forms.ValidationError as exc:
                return ('invalid', ' '.join(exc.messages))
            return ('valid', None)
        outcome = attempt(call)
        if missing:
            assert outcome == ('invalid', 'The ticked modules and features require ' + ', '.join(missing)
                               + ', which this deployment does not ship (TOMBSTONED_APPS).'), (key, outcome)
        else:
            assert 'does not ship' not in (outcome[1] or ''), (key, outcome)
        return key

    def read():
        unavailable = sorted(key for key in wanted if key not in available)
        outcome = apply_everything()
        if unavailable:
            assert outcome == ('refused', 'Setup areas require unavailable modules: ' + ', '.join(unavailable) + '.'), outcome
        else:
            assert outcome[0] == 'applied', outcome
        for key in keys:
            if form_seed(key) is not None:
                form_for(key)

    _, executed = observed(read)
    expected = []
    for path, line, key in configuration['sites']:
        if path.endswith('setup_area_application.py') and key not in wanted:
            continue
        if path.endswith('admin_capabilities.py') and form_seed(key) is None:
            continue
        expected.append((path, line, key))
    missing = [site for site in expected if tuple(site) not in executed.switches]
    assert missing == [], ('unexecuted deployment operands', missing)
    print(json.dumps({'tombstones': sorted(tombstones), 'reads': len(expected)}))
    from django.db import connections
    connections.close_all()


if __name__ == '__main__':
    main()
