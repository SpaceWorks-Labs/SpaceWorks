"""Export, backup and source-gate limits."""

from config.settings_runtime import DEBUG, ImproperlyConfigured, env
from config.settings_storage import LONGEST_UPLOAD_URL_SECONDS


def _drain_seconds(seconds):
    """An upload address cannot be taken back, so a drain never ends before the longest one does. The variable may
    make it longer; only a development server may make it shorter (the round-trip script passes 0)."""
    return max(seconds, 0 if DEBUG else LONGEST_UPLOAD_URL_SECONDS)


# A bounded repeatable-read snapshot is part of the export's correctness contract.
# Operators may tune the bound, but disabling it would pin PostgreSQL vacuum forever.
SPACE_RESTORE_VERIFY_ROW_CONTENT = env.bool("SPACE_RESTORE_VERIFY_ROW_CONTENT", default=False)
DATA_EXPORT_CONCEAL_FORBIDDEN = env.bool("DATA_EXPORT_CONCEAL_FORBIDDEN", default=False)
DATA_EXPORT_DEADLINE_SECONDS = env.int("DATA_EXPORT_DEADLINE_SECONDS", default=900)
DATA_EXPORT_PAGE_SIZE = env.int("DATA_EXPORT_PAGE_SIZE", default=500)
DATA_EXPORT_RETENTION_SECONDS = env.int(
    "DATA_EXPORT_RETENTION_SECONDS", default=7 * 24 * 60 * 60
)
SELFHOST_MOVE_ARTIFACT_RETENTION_DAYS = env.int(
    "SELFHOST_MOVE_ARTIFACT_RETENTION_DAYS", default=7
)
DATA_EXPORT_DOWNLOAD_TTL_SECONDS = env.int(
    "DATA_EXPORT_DOWNLOAD_TTL_SECONDS", default=5 * 60
)
TENANT_MIGRATION_GATE_LEASE_SECONDS = env.int(
    "TENANT_MIGRATION_GATE_LEASE_SECONDS", default=2 * 60 * 60
)
TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = _drain_seconds(env.int(
    "TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS", default=LONGEST_UPLOAD_URL_SECONDS
))
BACKUP_AGE_RECIPIENT = env("BACKUP_AGE_RECIPIENT", default="")
BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY = env(
    "BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY", default=""
)
BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY = env(
    "BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY", default=""
)
TENANT_MIGRATION_AGE_RECIPIENT = env(
    "TENANT_MIGRATION_AGE_RECIPIENT", default=""
)
TENANT_MIGRATION_AGE_IDENTITY_FILE = env(
    "TENANT_MIGRATION_AGE_IDENTITY_FILE", default=""
)
BACKUP_DOWNLOAD_TTL_SECONDS = env.int("BACKUP_DOWNLOAD_TTL_SECONDS", default=5 * 60)
BACKUP_LEASE_SECONDS = env.int("BACKUP_LEASE_SECONDS", default=2 * 60 * 60)
BACKUP_DECISION_SECONDS = env.int("BACKUP_DECISION_SECONDS", default=5 * 60)
BACKUP_PRESIGN_DRAIN_SECONDS = _drain_seconds(env.int(
    "BACKUP_PRESIGN_DRAIN_SECONDS", default=LONGEST_UPLOAD_URL_SECONDS
))
# The owner backs this server up another way, so "Automatic backups are off." is no problem to report.
BACKUPS_TAKEN_ELSEWHERE = env.bool("BACKUPS_TAKEN_ELSEWHERE", default=False)
BACKUP_OPS_DIR = env("BACKUP_OPS_DIR", default="/var/lib/spaceworks/ops")
# The same folder as the server's owner sees it; only named in texts, never opened by the app.
SPACEWORKS_OPS_HOST_DIR = env("SPACEWORKS_OPS_HOST_DIR", default="/var/lib/spaceworks/ops").rstrip("/")
TENANT_DUMP_STAGING_DIR = env("TENANT_DUMP_STAGING_DIR", default="")
TENANT_DUMP_STAGING_MAX_AGE_SECONDS = env.int(
    "TENANT_DUMP_STAGING_MAX_AGE_SECONDS", default=7 * 24 * 60 * 60
)
# Beat runs return reminders hourly; the internal cron endpoint remains a manual/external fallback.
REMINDER_SWEEP_BATCH_SIZE = env.int("REMINDER_SWEEP_BATCH_SIZE", default=200)
if REMINDER_SWEEP_BATCH_SIZE < 1:
    raise ImproperlyConfigured("REMINDER_SWEEP_BATCH_SIZE must be positive.")
