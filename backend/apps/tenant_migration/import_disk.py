"""Refuse a move archive the disk cannot take, before writing it (decision 2402)."""
import shutil

from django.utils.translation import gettext

from .protocol_errors import ImportStateError

RESERVE_BYTES = 1024 ** 3


class ImportDiskFullError(ImportStateError):
    code = "server_disk_full"


def require_room(directory, needed, *, reserve=RESERVE_BYTES):
    """`needed` is what is still to be written; `reserve` stays free for the rest of the server."""
    if shutil.disk_usage(directory).free < needed + reserve:
        gib = -(-(needed + reserve) // 1024 ** 3)
        raise ImportDiskFullError(gettext(
            "The server does not have enough free disk space for this archive. Free up space until %(gib)d GiB "
            "are available, then try again.") % {"gib": gib})
