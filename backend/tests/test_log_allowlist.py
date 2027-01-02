"""Only known safe fields leave the process: every logger, every level (no database)."""
import ast
import json
import logging
import subprocess
import sys
from pathlib import Path

from config.log_redaction import FIELDS
from config.log_setup import JsonFormatter

BACKEND = Path(__file__).resolve().parents[1]
SECRETS = ("person@example.org", "s3cr3t-t0ken", "h1dden-argument", "r3turned-value", "pr0vider-answer")

# A real Celery tracer, a failing and a succeeding task, and a request with a token in its address, at DEBUG.
_WORKER = """
import os
os.environ.update(DJANGO_SETTINGS_MODULE='config.settings', LOG_JSON='true', LOG_LEVEL='DEBUG')
import django, logging
django.setup()
from celery import Celery
from celery.app import trace
from django.test import RequestFactory
from config.celery import app as project
project.log.setup(loglevel="INFO")

app = Celery(set_as_current=False)
MEDIA = "/api/v1/integrations/notification-media/s3cr3t-t0ken.pdf"

@app.task(name="probe.boom")
def boom(address, note):
    try:
        raise KeyError("pr0vider-answer")
    except KeyError as exc:
        raise ValueError(f"no mail for {address} at {MEDIA}") from exc

@app.task(name="probe.echo")
def echo(value):
    return "r3turned-value"

for task in (boom, echo):
    args = ("person@example.org", "h1dden-argument")[: 2 if task is boom else 1]
    context = {"id": "t-1", "name": task.name, "args": repr(args), "kwargs": "{}", "eta": None}
    trace.logger.info(trace.LOG_RECEIVED, context, extra={"data": context})
    trace.build_tracer(task.name, task, app=app, eager=False, propagate=False)(
        "t-1", args, {}, {"id": "t-1", "task": task.name, "argsrepr": repr(args), "kwargsrepr": "{}"})

request = RequestFactory().get("/api/v1/public/pay/s3cr3t-t0ken", {"email": "person@example.org", "token": "s3cr3t-t0ken"})
logging.getLogger("django.request").warning("Not Found: %s", request.path, extra={"status_code": 404, "request": request})
log = logging.getLogger("apps.probe")
try:
    boom("person@example.org", "h1dden-argument")
except ValueError as exc:
    log.exception("probe_failed", extra={"error_type": type(exc).__name__, "reason": {"path": MEDIA},
                                         "recipient": "person@example.org", "count": 3})
    log.debug("retry after %s", exc)
    logging.getLogger("third.party").debug("GET /x?token=s3cr3t-t0ken Authorization: Bearer s3cr3t-t0ken")
"""


def test_a_real_task_failure_and_a_tokened_request_leave_no_secret():
    done = subprocess.run([sys.executable, "-c", _WORKER], capture_output=True, text=True, timeout=180, cwd=BACKEND)
    assert done.returncode == 0, done.stderr[-3000:]
    output = done.stdout + done.stderr
    assert [secret for secret in SECRETS if secret in output] == []
    lines = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    failed = next(line for line in lines if line["logger"] == "celery.app.trace" and "raised" in line["message"])
    assert "probe.boom[t-1]" in failed["message"] and "ValueError" in failed["message"]
    assert failed["data"] == {"id": "t-1", "name": "probe.boom"}
    assert "in boom" in failed["exception"] and "KeyError" in failed["exception"]
    ours = next(line for line in lines if line["message"] == "probe_failed")
    assert (ours["error_type"], ours["count"]) == ("ValueError", 3) and "recipient" not in ours
    assert ours["reason"] == {"path": "/api/v1/integrations/notification-media/[redacted].pdf"}


def test_celery_data_and_nested_values_are_cut_down():
    record = logging.LogRecord("celery.app.trace", logging.INFO, __file__, 1, "ran", (), None)
    record.data = {"id": "t", "args": "('person@example.org',)", "traceback": "s3cr3t-t0ken"}
    assert json.loads(JsonFormatter().format(record))["data"] == {"id": "t"}


_LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical", "log"}


def _literal_extra_keys():
    for path in (BACKEND / "apps").rglob("*.py"):
        if "migrations" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in _LOG_METHODS:
                for keyword in node.keywords:
                    if keyword.arg == "extra" and isinstance(keyword.value, ast.Dict):
                        yield from (key.value for key in keyword.value.keys if isinstance(key, ast.Constant))


# Named in ``extra=`` today and deliberately not written when the value is text.
# "to" and "from" are written when they hold a timestamp, "type" and "ip_key" can hold an address.
_DROPPED = {"identity", "ip_key", "public_code", "type", "to", "from"}


def test_every_extra_field_in_the_code_is_allowed_or_dropped_on_purpose():
    numeric = {"accountability", "ambiguous", "amount", "applied", "archive_bearers_cleared", "attempt",
               "attempts", "attested", "boundaries", "bytes", "candidate_count", "checked", "configured",
               "cooldown_seconds", "counter", "data_export_bearers_cleared", "deleted", "dry_run",
               "duration_ms", "elapsed_seconds", "expired_size_bytes", "failure_count", "found", "generation",
               "granted", "has_callback", "hmac_credentials_present", "http_status", "invalid_token",
               "keys", "open_streams", "origin_present", "page_bytes", "presign_leases", "removed",
               "retryable", "size", "tenant_dump_bearers_cleared", "trusted_proxy_count", "version",
               "weight"}
    unknown = {key for key in _literal_extra_keys()
               if key not in FIELDS | numeric | _DROPPED and not key.endswith(("_id", "_ids", "_id_snapshot"))}
    assert sorted(unknown) == []
