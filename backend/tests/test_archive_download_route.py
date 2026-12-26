"""Archive downloads go to the service without a request time limit (review G2-11)."""
import re
from pathlib import Path

import pytest
from django.urls import reverse

ROOT = Path(__file__).resolve().parents[2]
UUID = "0f9b1c2e-0000-4000-8000-000000000001"


def _addresses():
    return [reverse("backup-archive-download", args=(UUID, "t")), reverse("data-export-download", args=(UUID, "t")),
            reverse("selfhost-move-download", args=(UUID, "t"))]


def _proxy_files():
    """Every proxy file in the repository that sends API traffic on, found, not listed (review G3-1)."""
    found = []
    for folder in ("deploy", "docker", "frontend"):
        for pattern in ("Caddyfile*", "*.caddy", "*.conf"):
            found += [p for p in (ROOT / folder).rglob(pattern) if "node_modules" not in p.parts]
    routes = re.compile(r"/api/v1/live|location /api/|path [^\n]*/api/\*")
    return {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8")
            for p in found if routes.search(p.read_text(encoding="utf-8"))}


def test_every_archive_download_address_matches_the_proxy_rules():
    proxies = _proxy_files()
    assert {"deploy/Caddyfile", "deploy/Caddyfile.saas", "deploy/Caddyfile.saas-install",
            "deploy/nginx.api-only.conf", "frontend/nginx.conf"} <= set(proxies)
    for name, text in proxies.items():
        for address in _addresses():
            if name.endswith(".conf"):
                rule = re.search(r"location ~ (\S*data-exports/download\S*) \{(.*?)\n    \}", text, re.S)
                assert rule and re.match(rule.group(1), address) and "http://live:8000" in rule.group(2), name
            else:
                matcher = re.search(r"@archive_download path (.+)", text)
                assert matcher, name
                assert any(address.startswith(p.rstrip("*")) for p in matcher.group(1).split()), (name, address)
                assert re.search(r"handle @archive_download \{\s*reverse_proxy live:8000", text), name


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml"])
def test_the_download_service_reads_the_move_files(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    block = re.split(r"(?m)^  [a-z_-]+:\s*$", text.split("\n  live:", 1)[1])[0]
    assert "/work:/var/lib/spaceworks/ops/work:ro" in block
