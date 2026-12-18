"""Run-owned secure staging with conservative crash cleanup."""

import json
import logging
from pathlib import Path
import shutil
import time

from django.conf import settings


logger = logging.getLogger(__name__)
MARKER = ".spaceworks-tenant-dump-owner.json"
MARKER_KIND = "spaceworks-tenant-dump-capture-v1"


def staging_base():
    if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed":
        import tempfile
        return Path(tempfile.gettempdir(), "spaceworks-tenant-captures")
    configured = getattr(settings, "TENANT_DUMP_STAGING_DIR", "")
    return Path(configured or Path(settings.BACKUP_OPS_DIR, "tenant-dump-captures"))


def capture_root(capture_id):
    return staging_base() / str(capture_id)


def create_capture_root(capture_id):
    base = staging_base()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    base.chmod(0o700)
    root = capture_root(capture_id)
    root.mkdir(mode=0o700, exist_ok=False)
    root.chmod(0o700)
    marker = root / MARKER
    marker.write_text(
        json.dumps(
            {"kind": MARKER_KIND, "capture_id": str(capture_id), "created_at": time.time()},
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    marker.chmod(0o600)
    return root


def require_owned_root(capture_id):
    root = capture_root(capture_id)
    if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed" and not root.exists():
        from .cloud_capture_staging import hydrate
        root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        hydrate(capture_id, root)
    try:
        payload = json.loads((root / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError("Lane D staging is missing its ownership marker.") from exc
    if (not isinstance(payload, dict) or payload.get("kind") != MARKER_KIND
            or payload.get("capture_id") != str(capture_id)):
        raise RuntimeError("Lane D staging ownership does not match the capture.")
    return root


def delete_owned_root(capture_id):
    if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed":
        from apps.backup.managed.staging import retire_owner
        retire_owner(capture_id)
        root = capture_root(capture_id)
        if root.exists():
            shutil.rmtree(root)
        return
    root = require_owned_root(capture_id)
    shutil.rmtree(root)


def sweep_stale_staging(*, now=None):
    base = staging_base()
    if not base.is_dir():
        return 0
    cutoff = (now or time.time()) - int(
        getattr(settings, "TENANT_DUMP_STAGING_MAX_AGE_SECONDS", 7 * 24 * 60 * 60)
    )
    removed = 0
    for root in base.iterdir():
        if not root.is_dir():
            continue
        try:
            payload = json.loads((root / MARKER).read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Invalid staging ownership marker.")
            owned = payload.get("kind") == MARKER_KIND and payload.get("capture_id") == root.name
            created_at = payload.get("created_at")
            if owned and isinstance(created_at, (int, float)) and not isinstance(created_at, bool) and 0 < created_at < cutoff:
                shutil.rmtree(root)
                removed += 1
        except (OSError, TypeError, ValueError) as exc:
            logger.warning("tenant_dump_staging_unowned_or_invalid", extra={
                "path": str(root), "exception_type": type(exc).__name__,
            })
    return removed
