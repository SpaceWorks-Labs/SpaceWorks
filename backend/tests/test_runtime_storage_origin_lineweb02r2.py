"""line-web-02-r2 F2/F3: the frontend runtime config publishes the object-storage origin.

Prebuilt images carry no build-time VITE_EVENT_UPLOAD_ORIGINS, so the browser learns the storage
origin it may upload to and download from (lib/storageUpload.ts, lib/urlSafety.ts) from config.js,
derived from the backend's AWS_S3_PUBLIC_ENDPOINT_URL.
"""

import os
import subprocess

import pytest
import yaml

from tests.test_release_asset_installer import ROOT, SH

pytestmark = pytest.mark.skipif(not SH, reason="requires POSIX sh")


def _write_config(tmp_path, **settings):
    env = {
        **{name: os.environ[name] for name in ("PATH", "SystemRoot") if name in os.environ},
        "TENANT_CONFIG_PATH": str(tmp_path / "config.js"),
        **settings,
    }
    return subprocess.run([SH, str(ROOT / "frontend/docker-entrypoint.d/30-write-config.sh")],
                          env=env, capture_output=True, text=True, timeout=10)


@pytest.mark.parametrize(("endpoint", "origin"), [
    ("https://Files.Example.test/bucket?x=1", "https://files.example.test"),
    ("http://localhost:9000", "http://localhost:9000"),
    ("https://abc.r2.cloudflarestorage.com", "https://abc.r2.cloudflarestorage.com"),
])
def test_storage_origin_is_published_from_the_public_endpoint(tmp_path, endpoint, origin):
    result = _write_config(tmp_path, AWS_S3_PUBLIC_ENDPOINT_URL=endpoint)
    assert (result.returncode, result.stderr) == (0, "")
    assert f'storageOrigins: ["{origin}"],' in (tmp_path / "config.js").read_text(encoding="utf-8")


def test_no_endpoint_publishes_no_storage_origin(tmp_path):
    result = _write_config(tmp_path)
    assert result.returncode == 0
    assert "storageOrigins: []," in (tmp_path / "config.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("endpoint", ["ftp://files.example.test", "https://user@evil.test/x", "files.example.test"])
def test_a_non_http_endpoint_or_one_with_credentials_is_refused(tmp_path, endpoint):
    result = _write_config(tmp_path, AWS_S3_PUBLIC_ENDPOINT_URL=endpoint)
    assert (result.returncode, result.stderr) == (
        1, "Invalid runtime config: AWS_S3_PUBLIC_ENDPOINT_URL must be an http(s) URL\n")
    assert not (tmp_path / "config.js").exists()


@pytest.mark.parametrize("compose", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml"])
def test_every_frontend_container_receives_the_public_storage_endpoint(compose):
    frontend = yaml.safe_load((ROOT / compose).read_text(encoding="utf-8"))["services"]["frontend"]
    assert "AWS_S3_PUBLIC_ENDPOINT_URL" in frontend["environment"]
