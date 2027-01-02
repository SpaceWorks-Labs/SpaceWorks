"""Writers/projections that read deployment availability, and prerequisite-feature policy reads (round 6)."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from django.conf import settings
from django.db import connection

from apps.audit.models import AuditLog
from apps.makerspaces.capabilities import FEATURES
from apps.makerspaces.capability_eligibility import configuration_feature_enabled
from apps.makerspaces.capability_validation import required_feature_closure
from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES, LOAN_FEATURES
from apps.makerspaces.models import Makerspace
from apps.makerspaces.module_registry import BY_KEY
from apps.makerspaces.platform import module_enabled
from apps.separability.tombstones import SEPARABLE_APPS
from tests.census.creator_observations_census_D01 import snapshot
from tests.census.links_census_D13 import gate_sites
from tests.census.read_sites_census_D13 import observed, reader_cycle
from tests.census.round4_readers_census_D13 import family_cases
from tests.census.round6_readers_census_D13 import LOANS_MASTER_READERS, PREREQUISITE_READERS
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]
CONFIG = 'apps/makerspaces/capability_eligibility.py'


def test_cold_start_writers_and_projections_keep_tenant_configuration():
    assert connection.get_autocommit() and not connection.in_atomic_block
    space = world('d13-deployment-writers', set(BY_KEY))
    retained = snapshot((type(space).objects.filter(pk=space.pk),))
    audits = set(AuditLog.objects.values_list('pk', flat=True))
    removed = {row.app_label for row in BY_KEY.values()} & SEPARABLE_APPS
    if 'events' in removed:
        removed.add('event_reimbursements')  # the real environment parser implies it
    for phase, tombstones in (('on', set()), ('off', removed), ('restored', set())):
        environment = dict(os.environ, TOMBSTONED_APPS=','.join(sorted(tombstones)), SPACEWORKS_EDITION='makerspace')
        configuration = {'database': settings.DATABASES['default'], 'space_id': space.pk,
                         'tombstones': sorted(tombstones), 'modules': space.enabled_modules,
                         'features': space.enabled_features}
        result = subprocess.run([sys.executable, '-m', 'tests.census.deployment_writers_census_D13'],
            input=json.dumps(configuration), text=True, capture_output=True, check=False,
            cwd=Path(__file__).resolve().parents[2], env=environment, timeout=600)
        assert result.returncode == 0, (phase, result.stdout[-2000:], result.stderr[-4000:])
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        assert payload['tombstones'] == sorted(tombstones)
        assert payload['available'] == sorted(key for key, row in BY_KEY.items() if row.app_label not in tombstones)
        assert snapshot((type(space).objects.filter(pk=space.pk),)) == retained, phase
        # Every writer ran in a rolled-back transaction: no tenant audit survives a boot.
        assert set(AuditLog.objects.values_list('pk', flat=True)) == audits, phase


def _dependents(key):
    """Features whose policy reads `key`: the special masters first, then every declared requires_features."""
    special = {'loans.enabled': ['inventory.self_checkout'], 'finance.donations': ['finance.sponsors']}.get(key, [])
    return special + sorted(name for name in FEATURES if key in FEATURES[name].requires_features)


PREREQUISITES = sorted({case[2].split(':', 1)[1] for case in family_cases(PREREQUISITE_READERS, features=True)})


@pytest.mark.parametrize('key', PREREQUISITES)
def test_configuration_policy_reads_each_prerequisite_feature_both_ways(key):
    """The policy is a pure function of the loaded configuration: stored state alone decides each read."""
    modules = sorted(BY_KEY)
    dependents = _dependents(key)
    assert dependents, key
    required = {(CONFIG, line, 'feature:' + key) for (_, upstream), rows in gate_sites().items()
                if upstream == 'feature:' + key
                for path, function, line in rows if (path, function) in set(PREREQUISITE_READERS)}
    assert required
    for phase, expected in (('on', True), ('off', False), ('restored', True)):
        reached = set()
        for dependent in dependents:
            stored = required_feature_closure({dependent}) | {key}
            stored = stored if expected else stored - {key}
            if dependent in LOAN_FEATURES and key != 'loans.enabled':
                stored = stored | {'loans.enabled'}  # a loan feature also reads the loan master (loan_visibility)
            loaded = Makerspace(slug='d13-policy', name='d13 policy', enabled_modules=modules,
                                enabled_features=sorted(stored))
            result, executed = observed(lambda: configuration_feature_enabled(loaded, dependent))
            assert result is expected, (key, dependent, phase)
            reached |= executed.switches
            # The prerequisite alone does not enable the dependent: without the dependent it stays off.
            gone = Makerspace(slug='d13-policy', name='d13 policy', enabled_modules=modules,
                              enabled_features=sorted(stored - {dependent}))
            assert configuration_feature_enabled(gone, dependent) is False
        assert required <= reached, (key, phase, sorted(required - reached))


@pytest.mark.parametrize('module', sorted(INVENTORY_ONLY_MODULES & {'stocktake', 'bulk_import', 'asset_units'}))
def test_inventory_master_switch_changes_inventory_only_modules_through_the_real_writer(module):
    space = world('d13-master-switch', {module}, features={'loans.enabled'})

    def read():
        space.refresh_from_db()
        return module_enabled(space, module)
    # set_feature (the audited settings PATCH) asserts exactly one capabilities audit per flip.
    reader_cycle(space, 'feature:loans.enabled', read, expected_on=True, expected_off=False,
                 readers=set(LOANS_MASTER_READERS))
