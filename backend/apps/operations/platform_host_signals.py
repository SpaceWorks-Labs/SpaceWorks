"""Facts about the server itself: free disk space, and whether it can send mail (persona-fx-backup F4, F6)."""
import shutil
from pathlib import Path

from django.conf import settings


def disk_snapshot():
    """The least free share, in percent, of the disks this container can see. None when there is no server disk.

    The operations folder is mounted from the server, and "/" lies where Docker keeps its data (database, files,
    images). On most servers that is one disk. A cloud deployment has no operations folder and is not checked.
    """
    work = Path(settings.BACKUP_OPS_DIR, "work")
    if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed" or not work.is_dir():
        return None
    disks = [shutil.disk_usage(path) for path in (work, Path("/"))]
    return {"free_percent": min(100 * disk.free / disk.total for disk in disks if disk.total)}


def mail_snapshot():
    """Read-only: ``PlatformEmailSettings.load()`` would create the row."""
    from apps.integrations.mail_providers.selection import environment_config, stored_config
    from apps.integrations.models import PlatformEmailSettings

    row = PlatformEmailSettings.objects.filter(pk=1).first()
    return {"configured": bool((row and stored_config(row)) or environment_config())}
