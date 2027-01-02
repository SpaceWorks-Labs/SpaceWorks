"""A proxy's own 502, 503 or 504 carries a reference, and the proxy logs it (text checks, no database)."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("name", ["Caddyfile", "Caddyfile.saas", "Caddyfile.saas-install"])
def test_each_caddyfile_names_the_request_on_the_way_in_and_in_its_own_errors(name):
    text = (ROOT / "deploy" / name).read_text(encoding="utf-8")
    assert "request_header X-Request-ID {http.request.uuid}" in text
    errors = text.split("handle_errors {", 1)[1].split("}\n\n", 1)[0]
    assert "header X-Request-ID {http.request.uuid}" in errors and "{err.status_code}" in errors


@pytest.mark.parametrize("relative", ["frontend/nginx.conf", "deploy/nginx.api-only.conf"])
def test_each_nginx_config_forwards_answers_and_logs_the_reference(relative):
    text = (ROOT / relative).read_text(encoding="utf-8")
    locations = [block for block in re.findall(r"^    location [^\n]*\{\n.*?^    \}\n", text, re.M | re.S)
                 if "proxy_pass" in block]
    assert locations
    for block in locations:
        assert "proxy_set_header X-Request-ID $edge_request_id;" in block
        if re.search(r"^\s+add_header ", block, re.M):
            assert "add_header X-Request-ID $proxy_request_id always;" in block
    assert "add_header X-Request-ID $proxy_request_id always;" in text
    log_format = re.search(r"log_format proxy_failure ([^\n]*);", text)[1]
    assert "request_id=$edge_request_id" in log_format
    assert not any(part in log_format for part in ("$request ", "$uri", "$request_uri", "$args"))
    assert "access_log /dev/stdout proxy_failure if=$proxy_failed;" in text


def test_only_the_bearer_locations_of_the_api_only_proxy_stay_silent():
    text = (ROOT / "deploy/nginx.api-only.conf").read_text(encoding="utf-8")
    silent = [line for line in re.findall(r"^    location [^\n]*\{\n.*?^    \}\n", text, re.M | re.S)
              if "access_log off;" in line]
    # The calendar feeds and the one-use archive downloads: both carry the secret in the address.
    assert len(silent) == 2 and r"\.ics" in silent[0]
    assert silent[1].startswith("    location ~ ^/api/v1/(?:backups/(?:download|selfhost-moves)|data-exports/download)/ {")
