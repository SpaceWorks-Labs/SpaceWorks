"""Three real boots: shipped, all separable module apps tombstoned, restored."""
import json
import os
from datetime import timedelta
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from django.conf import settings
from django.db import connection
from django.test import override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.event_reimbursements.config_models import ReimbursementProgramme
from apps.makerspaces.module_registry import BY_KEY
from apps.separability.tombstones import CORE_APPS, SEPARABLE_APPS
from tests.census.creator_observations_census_D01 import snapshot
from tests.census.round5_readers_census_D13 import round5_proofs
from tests.census.links_census_D13 import gate_sites
from tests.census.switches_census_D13 import world
from tests.events.checkin_helpers import make_event

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


@pytest.mark.parametrize('key', sorted(key for path, function, key in round5_proofs()
                                      if function == 'module_status'))
def test_module_status_reads_audited_tenant_switches_as_well_as_availability(key):
    from apps.makerspaces.module_install import module_status
    from tests.census.read_sites_census_D13 import reader_cycle
    from tests.census.switches_census_D13 import upstream_switch
    assert connection.get_autocommit() and not connection.in_atomic_block
    space = world('d13-tenant-module-status', {key})

    def call():
        space.refresh_from_db()
        row = next(row for row in module_status(space) if row['key'] == key)
        return (row['installed'], row['core'], row['available'])

    on = (True, BY_KEY[key].is_core, True)
    off = (upstream_switch(key)[0] != 'module', BY_KEY[key].is_core, True)
    # The module_status reader is a deployment-availability read. A tenant
    # uninstall changes installed; the three cold boots below prove available.
    reader_cycle(space, key, call, expected_on=on, expected_off=off,
                 readers={('apps/makerspaces/module_install.py', 'module_status')})


def test_cold_start_availability_readers_keep_tenant_configuration():
    assert connection.get_autocommit() and not connection.in_atomic_block
    space = world('d13-deployment-reader', set(BY_KEY))
    event = make_event(space)
    root = User.objects.get(username="d13-settings-root")
    programme = ReimbursementProgramme.objects.create(
        event=event, enabled=True, currency="USD", claim_due_at=timezone.now() + timedelta(days=30),
        approved_by=root, initialization_operation_id=uuid4(), initialization_digest="0" * 64,
    )
    retained = (type(space).objects.filter(pk=space.pk), ReimbursementProgramme.objects.filter(pk=programme.pk))
    before = snapshot(retained)
    audits = set(AuditLog.objects.values_list('pk', flat=True))
    owners = {row.app_label for row in BY_KEY.values()}
    assert owners <= SEPARABLE_APPS | CORE_APPS.keys()
    # A nonseparable owner's off-state is an invalid deployment. Prove the
    # exact rejection instead of pretending a tenant uninstall tombstones it.
    from apps.separability.checks import check_tombstones_are_legal
    for owner in sorted(owners - SEPARABLE_APPS):
        with override_settings(TOMBSTONED_APPS=frozenset({owner})):
            errors = check_tombstones_are_legal(None)
        assert [(error.id, error.msg) for error in errors] == [
            ('separability.E007', f'TOMBSTONED_APPS names {owner!r}, which is not a separable app.')]
    removed = owners & SEPARABLE_APPS
    # Events implies reimbursement tombstoning in the real environment parser.
    if 'events' in removed:
        removed.add('event_reimbursements')
    for phase, tombstones in (('on', set()), ('off', removed), ('restored', set())):
        environment = dict(os.environ, TOMBSTONED_APPS=','.join(sorted(tombstones)),
                           SPACEWORKS_EDITION='makerspace')
        configuration = {'database': settings.DATABASES['default'], 'space_id': space.pk,
                         'tombstones': sorted(tombstones), 'modules': space.enabled_modules, 'features': space.enabled_features,
                         'programme_id': programme.pk, 'audit_mac_master_key': settings.AUDIT_MAC_MASTER_KEY}
        result = subprocess.run([sys.executable, '-m', 'tests.census.deployment_readers_census_D13'],
            input=json.dumps(configuration), text=True, capture_output=True, check=False,
            cwd=Path(__file__).resolve().parents[2], env=environment, timeout=600)  # a cold start on a loaded CI runner outran 120 s (1589)
        assert result.returncode == 0, (phase, result.stdout, result.stderr)
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        assert payload['available'] == sorted(key for key, row in BY_KEY.items() if row.app_label not in tombstones)
        assert payload['read_sites'] == len({(path, line, key) for (_, key), rows in gate_sites().items()
            for path, function, line in rows if (path, function, key) in round5_proofs()})
        assert snapshot(retained) == before
        # The subprocess rolls back its write probe, including the audit rows.
        assert set(AuditLog.objects.values_list('pk', flat=True)) == audits
