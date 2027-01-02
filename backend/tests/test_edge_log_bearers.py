"""Bearer links stay out of the access log while the gate is closed, and out of Caddy's error log."""
from pathlib import Path

import pytest
from django.test import RequestFactory

from apps.backup.middleware import DeploymentRecoveryGateMiddleware

ROOT = Path(__file__).resolve().parents[2]


def test_a_gate_refusal_leaves_only_a_redacted_request_line():
    path = "/api/v1/public/pay/s3cr3t-t0ken/"
    request = RequestFactory().get(path, RAW_URI=path + "?x=1")
    assert DeploymentRecoveryGateMiddleware._refused("unavailable", request).status_code == 503
    for value in (request.META["PATH_INFO"], request.META["RAW_URI"], request.path, request.path_info):
        assert "s3cr3t" not in value and "[redacted]" in value


@pytest.mark.parametrize("name", ["Caddyfile", "Caddyfile.saas", "Caddyfile.saas-install"])
def test_each_caddyfile_drops_the_address_from_its_log(name):
    text = (ROOT / "deploy" / name).read_text(encoding="utf-8")
    options = text.split("\n}\n", 1)[0]
    assert "log default {" in options and "request>uri delete" in options
