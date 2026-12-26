"""Carry the request id across the Celery boundary.

``before_task_publish`` runs in the web process with the request's contextvar still bound,
so the id is copied into the message headers. ``task_prerun`` runs in the worker, where
Celery exposes custom headers as attributes on ``task.request``; the id is rebound there so
every log line the task emits shares it with the request that enqueued the work.

Eager execution (``CELERY_TASK_ALWAYS_EAGER``) never publishes, but it also never leaves the
thread, so the contextvar is simply inherited and these handlers are harmless no-ops.
"""
from logging.config import dictConfig

from celery.signals import (
    before_task_publish, heartbeat_sent, setup_logging, task_postrun, task_prerun,
)
from django.conf import settings

from apps.integrations.worker_liveness import record_heartbeat

heartbeat_sent.connect(record_heartbeat)

from config.request_id import get_request_id, reset_request_id, set_request_id

HEADER = "spaceworks_request_id"
_TOKEN_ATTR = "_spaceworks_request_id_token"


@setup_logging.connect
def configure_logging(**_kwargs):
    """Keep the project's logging in the worker and beat.

    Without a receiver Celery removes the root handlers and installs its own text one, which drops
    the JSON format, the request id and the redaction filter.
    """
    dictConfig(settings.LOGGING)


@before_task_publish.connect
def propagate_request_id(headers=None, **_kwargs):
    request_id = get_request_id()
    if request_id and headers is not None:
        headers.setdefault(HEADER, request_id)


def _header_from_task(task):
    request = getattr(task, "request", None)
    if request is None:
        return None
    value = getattr(request, HEADER, None)
    if value:
        return value
    raw_headers = getattr(request, "headers", None) or {}
    return raw_headers.get(HEADER) if isinstance(raw_headers, dict) else None


@task_prerun.connect
def bind_request_id(task=None, **_kwargs):
    request_id = _header_from_task(task)
    if request_id:
        setattr(task.request, _TOKEN_ATTR, set_request_id(request_id))


@task_postrun.connect
def unbind_request_id(task=None, **_kwargs):
    request = getattr(task, "request", None)
    token = getattr(request, _TOKEN_ATTR, None) if request is not None else None
    if token is not None:
        reset_request_id(token)
        delattr(request, _TOKEN_ATTR)


@task_postrun.connect
def record_scheduled_completion(task=None, state=None, retval=None, **_kwargs):
    from apps.operations.scheduler_telemetry import record_periodic_completion

    # A sweep that returns a failed count did not succeed. This runs after ``task_success`` marked it
    # failed, so passing SUCCESS here would clear that mark.
    if state == "SUCCESS" and isinstance(retval, dict) and retval.get("failed"):
        state = "FAILURE"
    record_periodic_completion(getattr(task, "name", None), state, error=retval)
