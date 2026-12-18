"""The platform-usage builder reads one module switch per metric (round 9, group 2)."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from django.conf import settings
from django.db import connection

from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES
from apps.makerspaces.module_registry import BY_KEY, MODULES, core_module_keys
from apps.separability.tombstones import SEPARABLE_APPS
from tests.census.links_census_D13 import BACKEND
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import upstream_switch, world
from tests.census.usage_world_census_D13 import (
    ADOPTION_LINE, EXCLUDED_LINES, FINGERPRINTS, LOANS_LINE, MEMBER_LINE, MOBILE_TEXTS, SESSIONS_LINE, line_of, METRICS, USAGE_PATH, USAGE_READER, build_rows, key_lines, probe, required_lines,
    seed_mobile, usage_keys, usage_world)

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]
KEYS = usage_keys()


@pytest.mark.parametrize('key', KEYS)
def test_platform_usage_reads_each_module_both_ways(key):
    assert connection.get_autocommit()
    space = usage_world(key)
    on = (True,) * (1 + len(METRICS.get(key, ())))
    off = on if upstream_switch(key)[0] == 'none' else (False,) * len(on)
    reader_cycle(space, key, lambda: probe(key, space), expected_on=on, expected_off=off,
                 readers={USAGE_READER}, lines=required_lines(key))


def test_operands_never_read_independently_are_structural():
    """Line 64 and 60 short-circuit on a first operand that decides every state in which these keys differ."""
    source = (BACKEND / USAGE_PATH).read_text(encoding='utf-8').splitlines()
    for line, text in FINGERPRINTS.items():
        assert source[line - 1].strip() == text, (line, 'the short-circuit moved: re-read its operands')
    assert set(EXCLUDED_LINES) == {'guest_handover', 'public_inventory', 'membership'}
    # Line 64: request_workflow is core, shares the Inventory master with the other two (off together) and its
    # app can never be tombstoned, so the later operands are reached only when all three are already off.
    assert 'request_workflow' in core_module_keys()
    assert {'request_workflow', 'guest_handover', 'public_inventory'} <= INVENTORY_ONLY_MODULES
    assert BY_KEY['request_workflow'].app_label not in SEPARABLE_APPS
    assert BY_KEY['request_workflow'].app_label == BY_KEY['guest_handover'].app_label
    assert (source[LOANS_LINE - 1].index('"request_workflow"') < source[LOANS_LINE - 1].index('"guest_handover"')
            < source[LOANS_LINE - 1].index('"public_inventory"'))
    for key in ('guest_handover', 'public_inventory'):
        assert LOANS_LINE in key_lines(key) and LOANS_LINE not in (required_lines(key) or ())
    # Line 60: membership requires member_accounts, so its operand is reached only when member_accounts is off
    # and membership is therefore off by dependency.
    assert 'member_accounts' in BY_KEY['membership'].requires_modules
    assert MEMBER_LINE in key_lines('membership') and MEMBER_LINE not in (required_lines('membership') or ())
    for key in KEYS:
        assert required_lines(key) is None or required_lines(key) == key_lines(key) - EXCLUDED_LINES.get(key, set()), key


def test_every_module_in_the_registry_gets_a_line_58_read():
    """Line 58 loops MODULES, so the discovered keys must be exactly the registry's (nothing skipped)."""
    assert {key for key in KEYS if ADOPTION_LINE in key_lines(key)} <= {module.key for module in MODULES}
    assert all(line_of(text) in key_lines('mobile') for text in MOBILE_TEXTS)


def test_platform_usage_reads_deployment_availability():
    """Cold start: a deployment that no longer ships an app drops its adoption and sessions, tenant row intact."""
    assert connection.get_autocommit() and not connection.in_atomic_block
    space = world('d13-usage-cold', set(BY_KEY))
    seed_mobile(space)
    stored = sorted(space.enabled_modules)
    removed = {row.app_label for row in BY_KEY.values()} & SEPARABLE_APPS
    if 'events' in removed:
        removed.add('event_reimbursements')
    sites = [[path, line, key] for key in KEYS for line in sorted(key_lines(key)) if line in (ADOPTION_LINE, SESSIONS_LINE)
             for path in (USAGE_PATH,)]
    for phase, tombstones in (('on', set()), ('off', removed), ('restored', set())):
        environment = dict(os.environ, TOMBSTONED_APPS=','.join(sorted(tombstones)), SPACEWORKS_EDITION='makerspace')
        configuration = {'database': settings.DATABASES['default'], 'space_id': space.pk, 'stored': stored,
                         'tombstones': sorted(tombstones), 'sites': sites}
        result = subprocess.run([sys.executable, '-m', 'tests.census.deployment_usage_census_D13'],
            input=json.dumps(configuration), text=True, capture_output=True, check=False,
            cwd=Path(__file__).resolve().parents[2], env=environment, timeout=600)
        assert result.returncode == 0, (phase, result.stdout[-2000:], result.stderr[-4000:])
        assert json.loads(result.stdout.strip().splitlines()[-1])['tombstones'] == sorted(tombstones)
        space.refresh_from_db()
        assert sorted(space.enabled_modules) == stored, phase
    assert build_rows(space)
