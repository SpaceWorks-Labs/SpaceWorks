"""Resolve one-use download ownership without consuming the bearer or opening storage."""

from hashlib import sha256

from django.utils import timezone


DOWNLOAD_ROUTES = frozenset({"backup-archive-download", "data-export-download"})


def download_target(name, kwargs):
    digest = sha256(kwargs["token"].encode()).hexdigest()
    if name == "backup-archive-download":
        from apps.backup.models import BackupArchive
        from apps.backup.services_access import DownloadTokenError, _validate_token

        row = BackupArchive.objects.filter(pk=kwargs["archive_id"]).first()
        validate = _validate_token
    else:
        from apps.data_export.models import DataExportJob
        from apps.data_export.services import DownloadTokenError, _validate_download

        row = DataExportJob.objects.filter(pk=kwargs["job_id"]).first()
        validate = _validate_download
    try:
        validate(row, digest, timezone.now())
    except DownloadTokenError:
        return None
    return row.makerspace_id
