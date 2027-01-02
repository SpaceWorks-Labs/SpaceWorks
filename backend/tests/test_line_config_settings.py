import io
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import environ
import pytest
from django.core.cache import caches
from django.core.cache.backends.redis import RedisCache
from django.core.exceptions import ImproperlyConfigured
from django.urls import path
from redis.exceptions import ConnectionError as RedisConnectionError

from apps.accounts.turnstile import TOKEN_HEADER
from apps.backup.middleware import DeploymentRecoveryGateMiddleware
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.middleware import SourceMigrationGateMiddleware, _locked_response
from cloud_contracts.deployment import parse_selection
from config.cloud_database import DatabaseConfigurationError
from config.cloud_settings.configuration import deployment_settings
from config.log_setup import JsonFormatter, RequestIdFilter
from config.request_id import normalize_request_id
from scripts.bootstrap_host_orchestration import _runtime_credentials
from scripts.transition_host_orchestration import _credentials
from tests.test_cloud_settings_conditions import import_settings


def test_bad_log_format_stays_inside_the_logging_handler(monkeypatch):
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestIdFilter())
    logger = logging.getLogger("line_config.malformed")
    logger.addHandler(handler)
    monkeypatch.setattr(logger, "propagate", False)
    monkeypatch.setattr(logging, "raiseExceptions", False)
    try:
        logger.warning("a %s %s", 1)
        logger.warning("next %s", "record")
    finally:
        logger.removeHandler(handler)
    # A bad format string is written without its arguments, rather than left to the handler to print them.
    assert [json.loads(line)["message"] for line in output.getvalue().splitlines()] == ["a %s %s", "next record"]


def test_too_slow_free_tick_names_the_setting(monkeypatch):
    monkeypatch.setenv("FREE_TICK_INTERVAL_SECONDS", "86400")
    monkeypatch.setenv("FREE_TICK_BUDGET_SECONDS", "20")
    monkeypatch.setenv("STORAGE_CAPABILITIES_FILE", "")
    selection = parse_selection({"SPACEWORKS_DEPLOYMENT_MODE": "managed", "SPACEWORKS_DEPLOYMENT_PROFILE": "free"})
    with pytest.raises(ImproperlyConfigured, match="FREE_TICK_INTERVAL_SECONDS.*28793"):
        deployment_settings(environ.Env(), selection)


def test_invalid_trusted_edge_network_refuses_startup(monkeypatch):
    for name, value in {
        "TRUST_FORWARDED_HOST": "True", "TRUSTED_EDGE_CIDRS": "10.0.0.0/33",
        "TRUSTED_EDGE_UPSTREAM_HOSTS": "upstream.example.test", "TRUSTED_PROXY_COUNT": "1",
        "TRUSTED_EDGE_INGRESS_SECRET": "a" * 32, "TRUST_X_FORWARDED_PROTO": "True",
    }.items():
        monkeypatch.setenv(name, value)
    selection = parse_selection({"SPACEWORKS_DEPLOYMENT_MODE": "managed", "SPACEWORKS_DEPLOYMENT_PROFILE": "full"})
    with pytest.raises(ImproperlyConfigured, match="TRUSTED_EDGE_CIDRS"):
        deployment_settings(environ.Env(), selection)
    monkeypatch.setenv("TRUSTED_EDGE_CIDRS", "10.0.0.0/24,2001:db8::/32")
    assert deployment_settings(environ.Env(), selection)["TRUSTED_EDGE_CIDRS"] == ["10.0.0.0/24", "2001:db8::/32"]


@pytest.mark.parametrize("header", [
    "Idempotency-Key", "If-Match", "Upload-Offset", "X-Client-Id", "X-Kiosk-Operator-Lease",
    "X-Publishable-Key", "X-Refresh-CSRF", "X-SpaceWorks-Locale", "X-Station-CSRF", "X-SW-Visit",
    TOKEN_HEADER,
])
def test_custom_request_headers_sent_by_the_spa_are_allowed(settings, header):
    assert header.lower() in settings.CORS_ALLOW_HEADERS


FREE_CAPS = ("FREE_DB_CAP_BYTES", "FREE_OBJECT_CAP_BYTES", "FREE_EMAIL_DAILY_CAP")
FREE_ENV = {
    "SPACEWORKS_DEPLOYMENT_MODE": "managed", "SPACEWORKS_DEPLOYMENT_PROFILE": "free",
    "SPACEWORKS_SECRET_FILE_MODE": "native", "DATABASE_CONNECTION_MODE": "direct",
    "DATABASE_URL": "postgres://runtime:password@db.example.test:5432/spaceworks?sslmode=require",
    "CLOUD_TASK_PROFILE": "brokerless", "CLOUD_SCHEDULER": "tick", "CELERY_RESULT_BACKEND": "",
    "LIVE_REDIS_URL": "", "CELERY_TASK_ALWAYS_EAGER": "True", "ALLOWED_HOSTS": "api.example.test",
    "FREE_TICK_INTERVAL_SECONDS": "600", "FREE_TICK_BUDGET_SECONDS": "20",
    "TRUST_FORWARDED_HOST": "False", "TRUSTED_EDGE_CIDRS": "", "STORAGE_CAPABILITIES_FILE": "",
}


def test_blank_daily_sms_and_free_caps_boot_as_none():
    names = ("OTP_SMS_DAILY_CAP", *FREE_CAPS)
    result = import_settings(
        f"import config.settings as s; assert all(getattr(s, key) is None for key in {names!r})",
        **FREE_ENV, **dict.fromkeys(names, ""),
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", ["OTP_SMS_DAILY_CAP", *FREE_CAPS])
def test_malformed_optional_caps_raise_a_named_configuration_error(name):
    result = import_settings("import config.settings", **FREE_ENV, **{name: "abc"})
    assert result.returncode == 1
    assert f"django.core.exceptions.ImproperlyConfigured: {name} must be blank or a non-negative integer." in result.stderr


def test_zero_daily_sms_cap_keeps_the_block_all_setting():
    result = import_settings(
        "import config.settings as s; assert s.OTP_SMS_DAILY_CAP == 0", **FREE_ENV, OTP_SMS_DAILY_CAP="0",
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", FREE_CAPS)
def test_zero_free_caps_keep_refusing_startup(name):
    result = import_settings("import config.settings", **FREE_ENV, **{name: "0"})
    assert result.returncode == 1
    assert f"django.core.exceptions.ImproperlyConfigured: {name} must be positive when configured." in result.stderr


def test_redis_outage_counter_and_cooldown_are_shared_between_django_cache_threads(settings, monkeypatch):
    settings.CACHES = {"default": {
        "BACKEND": "config.redis_cache.ResilientRedisCache",
        "LOCATION": "redis://cache.example.test:6379/3",
        "KEY_PREFIX": "line-config-thread-probe",
    }}
    calls = []

    def unavailable(self, key, *args, **kwargs):
        calls.append(key)
        raise RedisConnectionError("disconnected")

    monkeypatch.setattr(RedisCache, "set", unavailable)
    monkeypatch.setattr(RedisCache, "get", unavailable)
    written = Event()
    read = Event()

    def write_counter():
        backend = caches["default"]
        backend.set("attempts", 1, timeout=30)
        written.set()
        assert read.wait(5)
        return backend

    def read_counter():
        assert written.wait(5)
        backend = caches["default"]
        try:
            return backend, backend.get("attempts")
        finally:
            read.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        writer = pool.submit(write_counter)
        reader = pool.submit(read_counter)
        reader_backend, value = reader.result(timeout=7)
        assert reader_backend is not writer.result(timeout=7)
    assert value == 1
    assert calls == ["attempts"]


@pytest.mark.parametrize("read_credentials", [_runtime_credentials, _credentials])
def test_host_grants_reject_unsuffixed_or_malformed_pooler_logins(read_credentials):
    for username in ("postgres", "postgres.bad-ref"):
        with pytest.raises(DatabaseConfigurationError, match="project suffix"):
            read_credentials(f"postgresql://{username}:pw@aws-0.pooler.supabase.com/db")
    assert read_credentials("postgresql://my%2Erole.project123:p%40ss@aws-0.pooler.supabase.co/db") == ("my.role", "p@ss")


def test_trailing_newline_request_id_is_replaced():
    assert re.fullmatch("[a-f0-9]{32}", normalize_request_id("abc\n"))
    assert normalize_request_id("proxy:id-ABC123") == "proxy:id-ABC123"


def probe_view(request):
    pytest.fail("early refusal dispatched the protected view")


urlpatterns = [path("api/v1/cors-refusal-probe", probe_view, name="cors-refusal-probe")]


@pytest.mark.parametrize("case,status,code", [
    ("recovery", 503, "deployment_unavailable"),
    ("frozen", 423, "tenant_migration_quiesced"),
    ("host", 400, None),
])
def test_allowed_spa_can_read_early_refusal_responses(client, settings, monkeypatch, case, status, code):
    origin = "https://app.example.test"
    settings.CORS_ALLOWED_ORIGINS = [origin]
    settings.CORS_URLS_REGEX = r"^/api/"
    settings.ROOT_URLCONF = __name__
    settings.MIDDLEWARE = [
        entry for entry in settings.MIDDLEWARE if entry in {
            "apps.backup.middleware.DeploymentRecoveryGateMiddleware",
            "apps.tenant_migration.middleware.SourceMigrationGateMiddleware",
            "apps.makerspaces.middleware.TenantHostValidationMiddleware",
            "corsheaders.middleware.CorsMiddleware",
        }
    ]
    monkeypatch.setattr(DeploymentRecoveryGateMiddleware, "_load_mode", staticmethod(
        lambda: "unavailable" if case == "recovery" else "normal",
    ))
    monkeypatch.setattr("apps.operations.cloud_runtime.managed", lambda: False)
    monkeypatch.setattr("apps.operations.cloud_runtime.check", lambda: None)
    monkeypatch.setattr("apps.makerspaces.domain_verification.is_self_host", lambda: False)
    monkeypatch.setattr("apps.makerspaces.hosting.host_is_allowed", lambda host: False)

    def source_gate(self, request):
        if case == "frozen":
            return _locked_response(SourceMigrationGateClosed("Frozen."))
        return self.get_response(request)

    monkeypatch.setattr(SourceMigrationGateMiddleware, "__call__", source_gate)
    monkeypatch.setattr("apps.makerspaces.cors.origin_is_registered", lambda origin: False)
    url = "/api/v1/cors-refusal-probe"
    response = client.post(url, HTTP_ORIGIN=origin)
    assert response.status_code == status
    if code:
        assert response.json()["code"] == code
    else:
        assert response.content == b"Invalid host."
    assert response.headers["Access-Control-Allow-Origin"] == origin
    assert "origin" in response.headers["Vary"].lower().split(", ")

    preflight = client.options(url, HTTP_ORIGIN=origin, HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                               HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type")
    assert preflight.status_code == 200
    assert preflight.headers["Access-Control-Allow-Origin"] == origin
    denied = client.post(url, HTTP_ORIGIN="https://unregistered.example.test")
    assert denied.status_code == status
    assert "Access-Control-Allow-Origin" not in denied.headers
    denied_preflight = client.options(url, HTTP_ORIGIN="https://unregistered.example.test",
                                      HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST")
    assert denied_preflight.status_code == status
    assert "Access-Control-Allow-Origin" not in denied_preflight.headers
