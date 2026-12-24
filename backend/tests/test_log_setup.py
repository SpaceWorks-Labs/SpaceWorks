import json
import logging
from pathlib import Path

import pytest
from django.conf import settings

from config.log_setup import JsonFormatter, RequestIdFilter, build_logging


def _record(**extra):
    record = logging.LogRecord(
        name="apps.test", level=logging.INFO, pathname=__file__, lineno=1,
        msg="issued %s", args=("drill",), exc_info=None,
    )
    for key, value in extra.items():
        setattr(record, key, value)
    RequestIdFilter().filter(record)
    return record


def test_json_formatter_emits_one_object_with_extras_and_request_id():
    line = JsonFormatter().format(_record(audit_event_uuid="u-1", makerspace_id=7))
    payload = json.loads(line)
    assert payload["message"] == "issued drill"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "apps.test"
    assert payload["request_id"] == "-"
    assert payload["audit_event_uuid"] == "u-1"
    assert payload["makerspace_id"] == 7
    assert payload["ts"].endswith("+00:00")
    assert "\n" not in line


def test_json_formatter_serialises_non_json_extras_and_exceptions():
    try:
        raise ValueError("bad")
    except ValueError:
        import sys
        record = _record(reason=object(), weird="person")
        record.exc_info = sys.exc_info()
    payload = json.loads(JsonFormatter().format(record))
    assert payload["reason"].startswith("<object object") and "weird" not in payload
    assert payload["exception"].endswith("ValueError")  # the class, never the message


def test_build_logging_selects_formatter_and_levels():
    config = build_logging("DEBUG", json_output=True)
    assert config["handlers"]["console"]["formatter"] == "json"
    assert config["root"]["level"] == "WARNING"
    assert config["loggers"]["django.request"]["level"] == "WARNING"
    plain = build_logging("INFO", json_output=False)
    assert plain["handlers"]["console"]["formatter"] == "plain"
    assert "%(request_id)s" in plain["formatters"]["plain"]["format"]


def test_settings_wire_the_logging_config():
    assert settings.LOGGING["handlers"]["console"]["filters"] == ["request_id"]
    assert "config.request_id.RequestIdMiddleware" in settings.MIDDLEWARE
    # The recovery gate stays first and the calendar-feed redactor second; correlation
    # binds immediately after them so every later layer logs with an id.
    assert settings.MIDDLEWARE.index("config.request_id.RequestIdMiddleware") == 2


def test_tracebacks_and_extra_fields_are_redacted_in_both_formats():
    import sys

    from config.log_setup import RedactingFormatter

    path = "/api/v1/integrations/notification-media/s3cr3t-t0ken.pdf"
    try:
        raise ValueError(f"bad {path}")
    except ValueError:
        exc_info = sys.exc_info()
    for formatter in (JsonFormatter(), RedactingFormatter("%(message)s")):
        record = logging.LogRecord("apps.x", logging.ERROR, __file__, 1, "failed", (), exc_info)
        record.target = path
        output = formatter.format(record)
        assert "ValueError" in output and "s3cr3t-t0ken" not in output
    plain = build_logging("INFO", json_output=False)["formatters"]["plain"]
    assert plain["class"] == "config.log_setup.RedactingFormatter"


def test_a_request_is_logged_without_its_query_string():
    from django.test import RequestFactory

    from config import gunicorn_metrics, gunicorn_metrics_shared

    record = _record(request=RequestFactory().get("/api/v1/x", {"code": "SECRET", "q": "Ada"}), status_code=403)
    payload = json.loads(JsonFormatter().format(record))
    assert record.request == "GET /api/v1/x" == payload["request"]
    for config in (gunicorn_metrics, gunicorn_metrics_shared):
        assert not any(atom in config.access_log_format for atom in ("%(r)s", "%(q)s", "%(f)s"))
        assert "%(m)s %(U)s %(H)s" in config.access_log_format


def test_http_client_internals_stay_at_warning_even_at_debug():
    loggers = build_logging("DEBUG", json_output=False)["loggers"]
    for name in ("httpx", "httpcore", "hpack", "h2", "urllib3"):
        assert loggers[name]["level"] == "WARNING", name


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml",
                                  "docker-compose.managed.yml", "docker-compose.managed-brokerless.yml"])
def test_every_compose_backend_environment_passes_the_log_level(name):
    text = (Path(__file__).resolve().parents[2] / name).read_text(encoding="utf-8")
    assert "LOG_LEVEL: ${LOG_LEVEL:-INFO}" in text
