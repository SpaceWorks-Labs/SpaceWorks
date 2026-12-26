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


def test_every_archive_download_address_matches_the_proxy_rules():
    caddy = (ROOT / "deploy/Caddyfile").read_text(encoding="utf-8")
    matcher = re.search(r"@archive_download path (.+)", caddy).group(1).split()
    for address in _addresses():
        assert any(address.startswith(prefix.rstrip("*")) for prefix in matcher), address
        for name in ("frontend/nginx.conf", "deploy/nginx.api-only.conf"):
            text = (ROOT / name).read_text(encoding="utf-8")
            rule = re.search(r"location ~ (\S*data-exports/download\S*) \{(.*?)\n    \}", text, re.S)
            assert re.match(rule.group(1), address) and "http://live:8000" in rule.group(2), (name, address)


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml"])
def test_the_download_service_reads_the_move_files(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    block = re.split(r"(?m)^  [a-z_-]+:\s*$", text.split("\n  live:", 1)[1])[0]
    assert "/work:/var/lib/spaceworks/ops/work:ro" in block
