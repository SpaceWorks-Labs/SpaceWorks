"""Structured logging configuration.

Production emits one JSON object per line so a log shipper can index by ``request_id``,
``logger`` or any ``extra=`` key without regex; local development keeps the plain
single-line format because a human is reading it. Both carry the request id from
``config.request_id`` so the two formats differ only in shape, never in content.

Named ``log_setup`` rather than ``logging`` on purpose: a module called ``config.logging``
is one careless ``sys.path`` entry away from shadowing the standard library.
"""
import copy
import json
import logging
from datetime import UTC, datetime

from celery._state import get_current_task

from config.log_redaction import extra_fields, redact, safe_exception, safe_message, scrub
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
        if request is not None and not isinstance(request, str):
            record.request = _request_line(request)
        return True


def _request_line(request):
    """Method and redacted path. The query string holds search text, addresses and grants."""
    path = getattr(request, "path", None)
    if not isinstance(path, str):
        return type(request).__name__  # django.server passes the socket here
    return redact(f"{getattr(request, 'method', '')} {path}".strip())


class RedactingFormatter(logging.Formatter):
    """Writes only what ``config.log_redaction`` allows, whichever logger the record came from."""

    def format(self, record):
        clean = copy.copy(record)
        # exc_text is a cache shared between handlers: never reuse one, never leave ours behind.
        clean.msg, clean.args, clean.exc_text = safe_message(record), None, None
        return super().format(clean)

    def formatException(self, ei):
        return safe_exception(ei)

    def formatStack(self, stack_info):
        return scrub(super().formatStack(stack_info))


class JsonFormatter(RedactingFormatter):
    def format(self, record):
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": safe_message(record),
            "request_id": getattr(record, "request_id", None) or "-",
        }
        payload.update(extra_fields(record, _STANDARD_RECORD_ATTRS))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload, ensure_ascii=False, default=lambda value: type(value).__name__)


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
            # At DEBUG, HTTP/2 logs every header (the provider's bearer token, the push token in the
            # path) and urllib3 logs every request path.
            "hpack": {"level": "WARNING", "propagate": True},
            "h2": {"level": "WARNING", "propagate": True},
            "urllib3": {"level": "WARNING", "propagate": True},
        },
    }
