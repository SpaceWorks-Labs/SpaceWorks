"""Child-process reader contracts. Called by the orchestrator's tests only."""
import json
import sys


def main():
    configuration = json.load(sys.stdin)
    from django.conf import settings
    assert configuration['database']['NAME']
    settings.DATABASES = {'default': configuration['database']}
    settings.TOMBSTONED_APPS = frozenset(configuration['tombstones'])
    settings.SPACEWORKS_EDITION = 'makerspace'
    settings.AUDIT_MAC_MASTER_KEY = configuration['audit_mac_master_key']
    import django
    django.setup()
    from django.db import connections, transaction
    from apps.audit.models import AuditLog
    from apps.event_reimbursements.config_models import ReimbursementProgramme
    from apps.makerspaces.guards import SurfaceOff, require_module_for_servable
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.module_install import ModuleInstallError, install_module, module_status, uninstall_module
    from apps.makerspaces.module_registry import BY_KEY, with_dependencies
    from apps.makerspaces.platform import available_modules
    from apps.makerspaces.servability import servable_queryset
    from apps.makerspaces.scheduled_scope import source_configured
    from apps.operations.report_coverage import check_report_module_coverage
    from apps.separability.registry import runtime_active
    from config.locale_resolution import display
    from tests.census.links_census_D13 import gate_sites
    from tests.census.read_sites_census_D13 import observed
    from tests.census.round5_readers_census_D13 import DEPLOYMENT_READERS

    space = servable_queryset(Makerspace.objects.filter(pk=configuration['space_id'])).get()
    tombstones = set(configuration['tombstones'])
    # Expected availability is fixed by the boot configuration, independently of
    # the reader result. It never comes from module_available/runtime_active.
    available = {key for key, row in BY_KEY.items() if row.app_label not in tombstones}
    for row in BY_KEY.values():
        assert runtime_active(row.app_label) == (row.app_label not in tombstones)
    required = {(path, line, key) for (_, key), rows in gate_sites().items()
                for path, function, line in rows if (path, function) in DEPLOYMENT_READERS
                and not key.startswith('feature:')}

    def read():
        assert check_report_module_coverage() == []
        assert available_modules(space) == sorted(available)
        rows = module_status(space)
        assert len(rows) == len(BY_KEY)
        assert {row['key'] for row in rows} == set(BY_KEY)
        for row in rows:
            key = row['key']
            definition = BY_KEY[key]
            assert source_configured(space, key) == (key in available)
            missing = sorted(with_dependencies({key}) - available)
            try:
                installed = install_module(space, key)
            except ModuleInstallError as exc:
                assert missing
                assert str(exc) == (f"{', '.join(missing)} is not shipped by this deployment "
                                    '(TOMBSTONED_APPS). Enabling it would have no effect.')
            else:
                assert missing == []
                assert installed == []
            assert row == {'key': key, 'label': display(definition.label),
                'description': display(definition.description), 'installed': True,
                'core': definition.is_core, 'available': key in available,
                'requires': list(definition.requires_modules)}
            try:
                admitted = require_module_for_servable(space, key)
            except SurfaceOff as exc:
                assert key not in available
                assert (exc.status_code, str(exc.detail['code']), str(exc.detail['module'])) == (
                    404, 'module_disabled', key)
            else:
                assert key in available
                assert admitted.pk == space.pk
        check_reimbursement_clock()

    def check_reimbursement_clock():
        key = 'event_reimbursements'
        query = ReimbursementProgramme.objects.filter(pk=configuration['programme_id'], event__makerspace=space)
        clocks = AuditLog.objects.filter(makerspace=space, action='event.reimbursement.claim_clock_paused')
        assert query.get().clock_paused_at is None and not clocks.exists()
        with transaction.atomic():
            assert uninstall_module(space, key) == [key]
            assert key not in space.enabled_modules
            programme = query.get()
            if key in available:
                assert programme.clock_paused_at is not None
                assert clocks.get().target_id == str(programme.pk)
            else:
                assert programme.clock_paused_at is None and not clocks.exists()
            transaction.set_rollback(True)
        space.refresh_from_db()
        assert query.get().clock_paused_at is None and not clocks.exists()

    _, executed = observed(read)
    assert required <= executed.switches, ('unexecuted deployment operands', sorted(required - executed.switches))
    assert space.enabled_modules == configuration['modules']
    assert space.enabled_features == configuration['features']
    print(json.dumps({'read_sites': len(required), 'available': sorted(available)}))
    connections.close_all()


if __name__ == '__main__':
    main()
