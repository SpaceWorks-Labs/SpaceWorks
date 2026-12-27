"""Decision 2402: one request to the app is at most 10 MiB, in the app and in every proxy we ship."""
import re
from pathlib import Path

from django.test import RequestFactory

from apps.card_designs.photo_batch_intake import MAX_ZIP_BYTES
from apps.core.request_limit import REQUEST_MAX_BYTES, RequestSizeLimitMiddleware
from apps.tenant_migration.import_chunk_parser import CHUNK_MAX_BYTES
from apps.tenant_migration.import_upload import SINGLE_REQUEST_MAX_BYTES

ROOT = Path(__file__).resolve().parents[2]
UNITS = {"k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}


def _read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def _nginx_limits(source):
    return [int(number) * UNITS[unit.lower()]
            for number, unit in re.findall(r"client_max_body_size (\d+)([kmgKMG]);", source)]


def test_no_shipped_nginx_allows_more_for_the_app():
    generated = _read("scripts/setup-proxy-config.sh").split("server_name files.", 1)[0]
    for source in (_read("frontend/nginx.conf"), _read("deploy/nginx.api-only.conf"), generated):
        limits = _nginx_limits(source)
        assert limits and max(limits) <= REQUEST_MAX_BYTES
        for directive in ("proxy_request_buffering on;", "client_header_timeout", "client_body_timeout"):
            assert directive in source
    assert "proxy-body-size: 10m" in _read("charts/spaceworks/values.yaml")


def test_every_caddy_edge_limits_and_buffers_what_it_passes_to_the_app():
    app = r"reverse_proxy (?:@\w+ )?(?:backend:8000|live:8000|\{\$SPACEWORKS_WEB_UPSTREAM:frontend:80\})"
    for name in ("Caddyfile", "Caddyfile.saas", "Caddyfile.saas-install", "control-plane-true.caddy",
                 "control-tunnel-on.caddy"):
        source = _read(f"deploy/{name}")
        proxies = re.findall(app + r".*\n(.*)", source)
        assert proxies and all(line.strip() == "import app_buffer" for line in proxies), name
    for name in ("Caddyfile", "Caddyfile.saas", "Caddyfile.saas-install"):
        source = _read(f"deploy/{name}")
        assert "max_size 10MiB" in source and "    import app_limit\n" in source, name
        assert "read_header 10s" in source and "read_body 1h" in source, name
        # caddy 2.11.9 takes only these inside request_body; anything else stops it from starting.
        for block in re.findall(r"request_body[^{\n]*\{(.*?)\n\s*\}", source, re.S):
            assert {line.split()[0] for line in block.splitlines() if line.strip()} <= {"max_size", "set"}, name
        # Held in memory for every upload, signed in or not.
        assert re.findall(r"request_buffers (\S+)", source) == ["1MiB"], name


def test_the_host_proxy_limits_requests_per_address():
    app = _read("scripts/setup-proxy-config.sh").split("server_name files.", 1)[0]
    assert "limit_conn_zone $binary_remote_addr" in app and "limit_conn spaceworks_per_ip 100;" in app


def test_no_route_limit_of_the_app_exceeds_the_request_limit():
    assert REQUEST_MAX_BYTES == 10 * 1024 * 1024
    assert max(MAX_ZIP_BYTES, CHUNK_MAX_BYTES, SINGLE_REQUEST_MAX_BYTES) <= REQUEST_MAX_BYTES


def test_the_app_refuses_a_larger_request_without_reading_it():
    reached = []
    middleware = RequestSizeLimitMiddleware(lambda request: reached.append(request) or "passed")
    request = RequestFactory().post("/api/v1/admin/platform/tenant-migrations/imports", data=b"x", content_type="application/octet-stream")
    request.META["CONTENT_LENGTH"] = str(REQUEST_MAX_BYTES + 1)
    refused = middleware(request)
    assert refused.status_code == 413 and b"request_too_large" in refused.content and not reached
    request.META["CONTENT_LENGTH"] = str(REQUEST_MAX_BYTES)
    assert middleware(request) == "passed"
