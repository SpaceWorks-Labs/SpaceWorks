"""Boot real tombstones before exercising retained capture, export and import paths."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from django.db import connection

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_backup,
              pytest.mark.area_tenant_migration, pytest.mark.area_data_export, pytest.mark.area_analytics]


@pytest.mark.parametrize("case,expected", [
    ("backup", {"events": 1, "title": "Retained tombstoned workshop"}),
    ("export", {"events": 1, "title": "Retained tombstoned workshop"}),
    ("import", {"events": 1, "title": "Portable workshop", "staff_tracks": 0}),
    ("analytics", {"status": 404, "code": "report_not_found", "events": 1}),
])
def test_tombstoned_events_rows_travel_through_the_real_retained_pipeline(case, expected):
    backend = Path(__file__).resolve().parents[2]
    environment = {**os.environ, "DJANGO_SETTINGS_MODULE": os.environ.get("DJANGO_SETTINGS_MODULE", "config.settings"),
                   "TOMBSTONED_APPS": "events,event_reimbursements"}
    payload = json.dumps({"case": case, "database": connection.settings_dict}, default=str)
    result = subprocess.run([sys.executable, "-m", "tests.census.tombstone_cases_census_D13"],
        cwd=backend, env=environment, input=payload, text=True, capture_output=True, timeout=180)
    assert result.returncode == 0, result.stderr
    rows = [json.loads(line.split("\t", 1)[1]) for line in result.stdout.splitlines()
            if line.startswith("D13TOMBSTONE\t")]
    assert rows == [expected]
