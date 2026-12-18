"""Round 6, held cell 222: a tombstoned Events app travels through the real export worker and one-time download."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from django.db import connection

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_data_export, pytest.mark.area_events]


@pytest.mark.parametrize('case,expected', [
    ('export_worker', {'events': 1, 'status': 'available', 'downloads': 1}),
])
def test_tombstoned_events_rows_travel_through_the_real_export_worker_and_download(case, expected):
    backend = Path(__file__).resolve().parents[2]
    environment = {**os.environ, 'DJANGO_SETTINGS_MODULE': os.environ.get('DJANGO_SETTINGS_MODULE', 'config.settings'),
                   'TOMBSTONED_APPS': 'events,event_reimbursements'}
    payload = json.dumps({'case': case, 'database': connection.settings_dict}, default=str)
    result = subprocess.run([sys.executable, '-m', 'tests.census.tombstone_workers_census_D13'],
        cwd=backend, env=environment, input=payload, text=True, capture_output=True, timeout=300)
    assert result.returncode == 0, result.stderr[-4000:]
    rows = [json.loads(line.split('\t', 1)[1]) for line in result.stdout.splitlines()
            if line.startswith('D13TOMBSTONE\t')]
    assert rows == [expected]
