"""Setup areas and the admin capabilities form read deployment availability (round 8, group 1)."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from django.conf import settings
from django.db import connection

from apps.audit.models import AuditLog
from apps.makerspaces.module_registry import BY_KEY
from apps.separability.tombstones import SEPARABLE_APPS
from tests.census.creator_observations_census_D01 import snapshot
from tests.census.deployment_seeds_census_D13 import apply_areas_keys, form_seed, reachable
from tests.census.round8_readers_census_D13 import deployment_sites
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


def test_setup_and_admin_writers_read_deployment_availability():
    assert connection.get_autocommit() and not connection.in_atomic_block
    space = world('d13-deployment-forms', set(BY_KEY))
    retained = snapshot((type(space).objects.filter(pk=space.pk),))
    audits = set(AuditLog.objects.values_list('pk', flat=True))
    removed = {row.app_label for row in BY_KEY.values()} & SEPARABLE_APPS
    if 'events' in removed:
        removed.add('event_reimbursements')
    sites = [list(site) for site in deployment_sites()]
    assert sites
    for phase, tombstones in (('on', set()), ('off', removed), ('restored', set())):
        environment = dict(os.environ, TOMBSTONED_APPS=','.join(sorted(tombstones)), SPACEWORKS_EDITION='makerspace')
        configuration = {'database': settings.DATABASES['default'], 'space_id': space.pk,
                         'tombstones': sorted(tombstones), 'sites': sites}
        result = subprocess.run([sys.executable, '-m', 'tests.census.deployment_forms_census_D13'],
            input=json.dumps(configuration), text=True, capture_output=True, check=False,
            cwd=Path(__file__).resolve().parents[2], env=environment, timeout=600)
        assert result.returncode == 0, (phase, result.stdout[-2000:], result.stderr[-4000:])
        assert json.loads(result.stdout.strip().splitlines()[-1])['tombstones'] == sorted(tombstones)
        assert snapshot((type(space).objects.filter(pk=space.pk),)) == retained, phase
        assert set(AuditLog.objects.values_list('pk', flat=True)) == audits, phase


def test_unreached_keys_are_exactly_those_the_registry_never_routes_to_the_reader():
    from apps.makerspaces.admin_capability_completion import feature_needs
    from apps.makerspaces.capabilities import FEATURES
    from apps.makerspaces.module_registry import MODULES, core_module_keys, with_dependencies
    from tests.census.deployment_seeds_census_D13 import APPLY, FORM
    core = core_module_keys()
    depended_on = set().union(*(with_dependencies({m.key}) - {m.key} for m in MODULES))
    needed = set().union(*(feature_needs(key) for key in FEATURES))
    for path, line, key in deployment_sites():
        if path == APPLY[0]:
            assert reachable(APPLY[1], key) is (key in apply_areas_keys()), key
        else:
            # Independent derivation: only a non-core dependency of some module or feature is ever "added".
            assert reachable(FORM[1], key) is (key not in core and key in (depended_on | needed)), key
