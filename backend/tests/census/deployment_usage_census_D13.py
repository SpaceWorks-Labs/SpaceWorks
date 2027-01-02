"""Child-process contract for the platform-usage builder under a real `TOMBSTONED_APPS` (round 9, group 2).

Booted by `test_connections_census_D13_r8_usage.py`. Expectations come from the boot configuration and the tenant's
stored modules passed in by the parent, never from `module_available`.
"""
import json
import sys


def main():
    configuration = json.load(sys.stdin)
    from django.conf import settings
    settings.DATABASES = {'default': configuration['database']}
    settings.TOMBSTONED_APPS = frozenset(configuration['tombstones'])
    settings.SPACEWORKS_EDITION = 'makerspace'
    import django
    django.setup()
    from types import SimpleNamespace
    from apps.accounts.models import User
    from apps.makerspaces.module_registry import BY_KEY, MODULES
    from apps.operations.platform_scope import _platform_context_for_view
    from apps.operations.reports_platform_usage import build_platform_usage
    from tests.census.read_sites_census_D13 import observed

    tombstones = set(configuration['tombstones'])
    available = {key for key, row in BY_KEY.items() if row.app_label not in tombstones}
    context = _platform_context_for_view(SimpleNamespace(user=User.objects.get(username='d13-settings-root')))
    result, executed = observed(lambda: build_platform_usage(platform_context=context, limit=None).records)
    rows = [row for row in result if row['makerspace_id'] == configuration['space_id']]
    adopted = {row['entity_id'] for row in rows if row['metric'] == 'module_adoption'}
    expected = {module.key for module in MODULES if module.key in configuration['stored'] and module.key in available}
    assert adopted == expected, (sorted(adopted ^ expected))
    sessions = [row for row in rows if row['metric'] == 'active_app_sessions']
    assert bool(sessions) is ('mobile' in available), (sessions, sorted(tombstones))
    missing = [site for site in configuration['sites'] if tuple(site) not in executed.switches]
    assert missing == [], ('unexecuted availability operands', missing)
    print(json.dumps({'tombstones': sorted(tombstones), 'reads': len(configuration['sites'])}))
    from django.db import connections
    connections.close_all()


if __name__ == '__main__':
    main()
