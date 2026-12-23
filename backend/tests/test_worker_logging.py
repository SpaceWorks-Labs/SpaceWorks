"""The Celery worker and beat keep the project's JSON format, task identity and redaction."""
import json
import logging
import subprocess
import sys
from types import SimpleNamespace

from config import log_setup

_WORKER = """
import django, logging
django.setup()
from config.celery import app
app.log.setup(loglevel="INFO")
logging.getLogger("apps.worker_test").warning("GET /api/v1/integrations/notification-media/s3cr3t-t0ken.pdf")
"""


def test_celery_log_setup_keeps_the_json_format_and_redaction():
    env_code = "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); os.environ['LOG_JSON'] = 'true'\n"
    done = subprocess.run(
        [sys.executable, "-c", env_code + _WORKER], capture_output=True, text=True, timeout=120, check=True,
    )
    line = next(line for line in (done.stderr + done.stdout).splitlines() if "apps.worker_test" in line)
    payload = json.loads(line)
    assert payload["request_id"] == "-"
    assert "s3cr3t-t0ken" not in line


def test_records_inside_a_task_carry_the_task_identity(monkeypatch):
    # The task base class reads the database, so the current task is stood in for rather than run.
    task = SimpleNamespace(name="apps.x.sweep", request=SimpleNamespace(id="task-1"))
    monkeypatch.setattr(log_setup, "get_current_task", lambda: task)
    record = logging.LogRecord("apps.x", logging.INFO, __file__, 1, "ran", (), None)
    log_setup.RequestIdFilter().filter(record)
    assert (record.task_id, record.task_name) == ("task-1", "apps.x.sweep")
