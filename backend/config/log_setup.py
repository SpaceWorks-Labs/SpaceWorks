"""Structured logging configuration.

Production emits one JSON object per line so a log shipper can index by ``request_id``,
``logger`` or any ``extra=`` key without regex; local development keeps the plain
single-line format because a human is reading it. Both carry the request id from
``config.request_id`` so the two formats differ only in shape, never in content.

Named ``log_setup`` rather than ``logging`` on purpose: a module called ``config.logging``
is one careless ``sys.path`` entry away from shadowing the standard library.
"""
import json
import logging
from datetime import UTC, datetime

from celery._state import get_current_task

from config.request_id import get_request_id

# Attributes every LogRecord carries. Anything else on the record came from ``extra=`` and
# is worth surfacing as its own JSON key.
_STANDARD_RECORD_ATTRS = frozenset(
    {
        "args", "asctime", "created", "exc_info", "exc_text", "filename", "funcName",
        "levelname", "levelno", "lineno", "message", "module", "msecs", "msg", "name",
        "pathname", "process", "processName", "relativeCreated", "stack_info", "thread",
        "threadName", "taskName", "request_id",
    }
)


def redact(text: str) -> str:
    """Strip calendar, display-screen, confirmation and media capabilities out of any logged text."""
    from apps.events.middleware import redact_bearer_uri
    from apps.makerspaces.confirmation_secrets import redact_confirmation_credentials
    from apps.integrations.notification_media_secrets import redact_media_uri

    return redact_media_uri(redact_confirmation_credentials(redact_bearer_uri(text)))


class RequestIdFilter(logging.Filter):
    """Attach request identity and redact calendar and display-screen capabilities before formatting."""

    def filter(self, record):
        record.request_id = get_request_id() or "-"
        # Beat-started tasks have no request id; the task's own id is what traces them.
        task = get_current_task()
        if task is not None and task.request.id:
            record.task_id, record.task_name = task.request.id, task.name
        # Django logs 4xx responses inside the handler, before middleware unwinds
        # and replaces request.path for Gunicorn. Cover those earlier records too.
        try:
            message = record.getMessage()
            redacted = redact(message)
            if redacted != message:
                record.msg, record.args = redacted, ()
        except Exception:  # noqa: BLE001 - the handler owns formatting failures
            pass
        request = getattr(record, 'request', None)
        if request is not None:
            rendered = str(request)
            redacted_request = redact(rendered)
            if redacted_request != rendered:
                record.request = redacted_request
        return True


class RedactingFormatter(logging.Formatter):
    """Tracebacks are formatted after the filter ran, so they are redacted here."""

    def formatException(self, ei):
        return redact(super().formatException(ei))

    def formatStack(self, stack_info):
        return redact(super().formatStack(stack_info))


class JsonFormatter(RedactingFormatter):
    def format(self, record):
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None) or "-",
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                payload[key] = redact(value) if isinstance(value, str) else value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload, default=lambda value: redact(str(value)), ensure_ascii=False)


def build_logging(level: str, *, json_output: bool) -> dict:
    formatter = "json" if json_output else "plain"
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {
            "request_id": {"()": "config.log_setup.RequestIdFilter"},
        },
        "formatters": {
            "json": {"()": "config.log_setup.JsonFormatter"},
            "plain": {
                "class": "config.log_setup.RedactingFormatter",
                "format": "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s",
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "filters": ["request_id"],
                "formatter": formatter,
            },
        },
        "root": {"handlers": ["console"], "level": level},
        "loggers": {
            # Django's own request/security loggers are noisy at DEBUG; hold them at the
            # configured level but never below WARNING for the request logger, which
            # otherwise duplicates every 4xx the view already reported.
            "django": {"level": level, "propagate": True},
            "django.request": {"level": "WARNING", "propagate": True},
            "django.security": {"level": "WARNING", "propagate": True},
            "celery": {"level": level, "propagate": True},
            "apps": {"level": level, "propagate": True},
            # The HTTP client logs every full request URL at INFO, and some URLs carry a secret
            # (Apple and mobile push tokens). Failures are logged by the callers.
            "httpx": {"level": "WARNING", "propagate": True},
            "httpcore": {"level": "WARNING", "propagate": True},
        },
    }
