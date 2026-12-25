#!/usr/bin/env bash
# Make one encrypted whole-platform backup now, like "Back up now" on Platform > Data & recovery > Backup & restore in the staff console.
set +x
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ "${1:-}" != -h && "${1:-}" != --help ]] || { echo 'usage: scripts/backup-now.sh'; exit 0; }
[[ $# == 0 ]] || { echo 'usage: scripts/backup-now.sh' >&2; exit 64; }
source "$ROOT/scripts/install-owner.sh"
require_install_owner "$ROOT/scripts/backup-now.sh"
COMPOSE=("$ROOT/scripts/spaceworks-compose.sh" bundled)
source "$ROOT/scripts/compose-deployment.sh"
deployment_services

echo '[SpaceWorks backup] Making a whole-platform backup; this can take several minutes.'
# The app takes the shared operation lock itself, so this cannot overlap an update or a restore.
"${COMPOSE[@]}" run --rm --no-deps -T "$APP_SERVICE" --role management python manage.py shell -c '
import sys
from apps.backup.models import BackupArchive
from apps.backup.services_archives import create_archive
from apps.backup.tasks import run_backup_archive_task
archive = create_archive(None, scope=BackupArchive.Scope.DEPLOYMENT)
made = run_backup_archive_task(str(archive.pk))
archive.refresh_from_db()
if not made:
    sys.exit("The backup was not made: " + (archive.failure_detail or "see the backend log") + " Nothing else was changed.")
print(f"Backup {archive.pk} is ready ({archive.size_bytes} bytes), kept until {archive.expires_at:%Y-%m-%d}.")
' || { echo '[SpaceWorks backup] No new backup was made. Earlier backups are unchanged.' >&2; exit 1; }
echo '[SpaceWorks backup] Download it in the staff console under Platform > Data & recovery > Backup & restore, and keep a copy on another machine.'
