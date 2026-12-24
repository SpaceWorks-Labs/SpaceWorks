"""Nothing personal or secret reaches the log: cut down before rewriting, libraries held at WARNING."""
import logging
import subprocess
import sys
from pathlib import Path

from config.log_setup import JsonFormatter, RequestIdFilter, build_logging


def test_a_task_error_holding_a_media_link_loses_its_text_before_the_filter_rewrites_it():
    context = {"name": "apps.x", "id": "1", "description": "raised unexpected",
               "exc": "ValueError('Asha Rao +919876543210 /api/v1/integrations/notification-media/s3cr3t.pdf')",
               "traceback": "Traceback"}
    record = logging.LogRecord("celery.app.trace", logging.ERROR, "", 0,
                               "Task %(name)s[%(id)s] %(description)s: %(exc)s", (context,), None)
    RequestIdFilter().filter(record)
    for text in (record.getMessage(), JsonFormatter().format(record)):
        assert not any(value in text for value in ("Asha Rao", "9876543210", "s3cr3t"))


def test_debug_is_for_our_own_code_only():
    config = build_logging("DEBUG", json_output=False)
    assert config["root"]["level"] == "WARNING"
    assert config["loggers"]["apps"]["level"] == config["loggers"]["config"]["level"] == "DEBUG"
    for name in ("botocore", "boto3", "stripe"):
        assert config["loggers"][name]["level"] == "WARNING", name
    assert build_logging("ERROR", json_output=False)["root"]["level"] == "ERROR"


def test_a_library_debug_record_reaches_no_handler():
    code = """
import logging, logging.config
from config.log_setup import build_logging
logging.config.dictConfig(build_logging("DEBUG", json_output=True))
logging.getLogger("botocore.parsers").debug("Response body: PLAINKEY")
logging.getLogger("stripe").info("post_data=PAYER")
logging.getLogger("some.other.library").debug("PAYER")
logging.getLogger("apps.probe").debug("own_debug")
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                          capture_output=True, text=True, timeout=120, check=True)
    output = done.stdout + done.stderr
    assert "own_debug" in output and "PLAINKEY" not in output and "PAYER" not in output
