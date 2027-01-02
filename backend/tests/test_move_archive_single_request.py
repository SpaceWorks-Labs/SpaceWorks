"""One request never brings a huge move archive: large ones go in parts, each checked before it is read."""

from pathlib import Path

import pytest
from rest_framework.exceptions import ValidationError

from apps.tenant_migration import import_upload

ROOT = Path(__file__).resolve().parents[2]


def test_a_single_request_over_the_limit_is_refused_before_a_file_is_made():
    handler = import_upload.ImportArchiveUploadHandler()
    with pytest.raises(ValidationError):
        handler.handle_raw_input(None, {}, import_upload.SINGLE_REQUEST_MAX_BYTES + 1, b"boundary")
    assert not handler.created_paths
    handler.handle_raw_input(None, {}, import_upload.SINGLE_REQUEST_MAX_BYTES, b"boundary")


def test_no_shipped_nginx_takes_a_huge_body_for_the_app():
    for name in ("frontend/nginx.conf", "deploy/nginx.api-only.conf", "scripts/setup-proxy-config.sh"):
        source = (ROOT / name).read_text(encoding="utf-8")
        assert "tenant-migrations/imports" not in source, name
        assert "client_max_body_size 20g" not in source, name
