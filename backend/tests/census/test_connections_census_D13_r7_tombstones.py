"""Round 7, held cells 203, 217, 289: tombstoned Events through the real analytics worker and download,
backup task and per-space restore, and the tenant-import task wrapper (each in its own fresh-process boot)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from django.db import connection

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_analytics, pytest.mark.area_backup,
              pytest.mark.area_tenant_migration, pytest.mark.area_events]


def _keypair(directory, name):
    identity = directory / f'{name}.key'
    subprocess.run(['age-keygen', '-o', str(identity)], check=True, capture_output=True)
    recipient = subprocess.run(['age-keygen', '-y', str(identity)], check=True, capture_output=True,
                               text=True).stdout.strip()
    return identity, recipient


def _boot(case, extra=None):
    from tests import conftest as suite
    backend = Path(__file__).resolve().parents[2]
    environment = {**os.environ, 'DJANGO_SETTINGS_MODULE': os.environ.get('DJANGO_SETTINGS_MODULE', 'config.settings'),
                   'TOMBSTONED_APPS': 'events,event_reimbursements'}
    payload = json.dumps({'case': case, 'database': connection.settings_dict,
                          'keys': {'audit_mac': suite._TEST_AUDIT_MAC_MASTER_KEY,
                                   'signing_private': suite._TEST_BACKUP_PRIVATE_KEY,
                                   'signing_public': suite._TEST_BACKUP_PUBLIC_KEY}, **(extra or {})}, default=str)
    result = subprocess.run([sys.executable, '-m', 'tests.census.tombstone_workers_r7_census_D13'],
        cwd=backend, env=environment, input=payload, text=True, capture_output=True, timeout=600)
    assert result.returncode == 0, (result.stderr or result.stdout)[-4000:]
    return [json.loads(line.split('\t', 1)[1]) for line in result.stdout.splitlines()
            if line.startswith('D13TOMBSTONE\t')]


def test_tombstoned_events_schedule_is_skipped_by_the_real_worker_and_its_download_is_refused():
    assert _boot('analytics') == [{'skipped': 1, 'deliveries': 0, 'download': 404, 'events': 1}]


def test_tombstoned_events_rows_travel_through_the_real_backup_task_and_space_restore(tmp_path):
    if not all(shutil.which(binary) for binary in ('age', 'age-keygen')):
        pytest.skip('the backup task and space restore need age and age-keygen')
    _platform_identity, platform = _keypair(tmp_path, 'platform')
    server_identity, server = _keypair(tmp_path, 'server')
    age = {'platform': platform, 'server': server, 'identity': str(server_identity), 'ops': str(tmp_path / 'ops')}
    assert _boot('backup', {'age': age}) == [{'archive': 'available', 'restore': 'completed', 'title': 'Workshop'}]


def test_tombstoned_events_rows_travel_through_the_real_import_task_wrapper():
    assert _boot('import') == [{'status': 'completed', 'events': 1, 'staff_tracks': 0}]
