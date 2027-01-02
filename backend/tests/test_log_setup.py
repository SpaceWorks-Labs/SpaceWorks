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


def _lines(level, **extra):
    from config.log_setup import RedactingFormatter

    record = logging.LogRecord("apps.test", level, __file__, 1, "mail_enqueue_failed", (), None)
    for key, value in extra.items():
        setattr(record, key, value)
    RequestIdFilter().filter(record)
    return json.loads(JsonFormatter().format(record)), RedactingFormatter("%(message)s").format(record)


def test_a_failure_line_names_the_class_and_database_code_but_never_the_text():
    import sys

    from django.db.utils import OperationalError

    class DriverError(Exception):
        sqlstate = "40P01"

    try:
        try:
            raise DriverError("row of person@example.org")
        except DriverError as cause:
            raise OperationalError("deadlock for person@example.org") from cause
    except OperationalError:
        payload, plain = _lines(logging.WARNING)
        named, _ = _lines(logging.ERROR, failure_type="Chosen")
        quiet, _ = _lines(logging.INFO)
        traced, _ = _lines(logging.ERROR, exc_info=sys.exc_info())
    assert (payload["error_class"], payload["db_code"]) == ("OperationalError", "40P01")
    assert plain == "mail_enqueue_failed error_class=OperationalError db_code=40P01"
    assert named["failure_type"] == "Chosen" and "error_class" not in named
    assert "error_class" not in quiet
    assert traced["db_code"] == "40P01" and "error_class" not in traced and "person" not in json.dumps(traced)
    assert "person" not in plain + json.dumps(payload)


def test_a_line_outside_a_failure_gets_nothing_and_the_plain_format_keeps_a_named_class():
    payload, plain = _lines(logging.WARNING)
    assert "error_class" not in payload and "db_code" not in payload and plain == "mail_enqueue_failed"
    # The line of GitHub run #319: the caller named the class, the plain format dropped it.
    _, plain = _lines(logging.ERROR, error_class="IntegrityError", recipient="person@example.org")
    assert plain == "mail_enqueue_failed error_class=IntegrityError"


def _raising(**attributes):
    return type("DriverError", (Exception,), attributes)("row of person@example.org")


class _NoTruth:
    def __bool__(self):
        raise RuntimeError("person@example.org")


class _NoName(type):
    @property
    def __name__(cls):
        raise RuntimeError("person@example.org")


def _refuse(self):
    raise RuntimeError("person@example.org")


@pytest.mark.parametrize("json_output", [True, False])
@pytest.mark.parametrize("case", ["property", "truth", "class_name", "module_gone", "shutdown", "text", "dict", "lowercase",
                                  "newline"])
def test_a_strange_exception_costs_neither_the_line_nor_the_code_that_logs(monkeypatch, case, json_output):
    import io
    import sys

    from config.log_setup import RedactingFormatter

    error = {
        "property": lambda: _raising(sqlstate=property(_refuse)),
        "truth": lambda: _raising(sqlstate=_NoTruth()),
        "class_name": lambda: _NoName("DriverError", (Exception,), {})("person@example.org"),
        "text": lambda: _raising(sqlstate="row of person, Main Street 1"),
        "dict": lambda: _raising(pgcode={"row": "person"}),
        "lowercase": lambda: _raising(sqlstate="abcde"),
        "newline": lambda: _raising(sqlstate="40P01\n"),
    }.get(case, _raising)()
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(JsonFormatter() if json_output else RedactingFormatter("%(message)s"))
    logger = logging.Logger("apps.probe")  # not registered: nothing else hears it
    logger.addHandler(handler)
    try:
        raise error
    except Exception:  # noqa: BLE001
        with monkeypatch.context() as patch:
            if case == "module_gone":
                patch.setitem(sys.modules, "apps.core.db", None)
            if case == "shutdown":
                patch.delitem(sys.modules, "apps.core.db", raising=False)
                patch.setattr(sys, "meta_path", None)
            logger.warning("mail_enqueue_failed")
    line = out.getvalue()
    assert line.count("mail_enqueue_failed") == 1
    assert "db_code" not in line and "person" not in line and "Main Street" not in line
    if case in {"text", "dict", "lowercase", "newline"}:
        assert "DriverError" in line  # an unusable code costs only the code
