"""Two more kinds of 0.9.3 rows that a new database rule would refuse. Reads only."""

# accounts.0042_deployment_app_identity: one approved app without a space for each platform and environment.
DUPLICATE_APPS = """
    SELECT r.platform, r.environment, r.id, r.app_id
    FROM accounts_nativeappregistration r
    WHERE r.status = 'approved' AND r.makerspace_id IS NULL AND EXISTS (
        SELECT 1 FROM accounts_nativeappregistration o
        WHERE o.platform = r.platform AND o.environment = r.environment AND o.id <> r.id
          AND o.status = 'approved' AND o.makerspace_id IS NULL)
    ORDER BY r.platform, r.environment, r.id
"""
# backup.0034_main_component_only: only the main part of an archive may be on record.
OLD_ARCHIVE_PARTS = "SELECT COUNT(*) FROM backup_backupartifactcomponent WHERE kind <> 'main'"


def duplicate_app_problems(cursor):
    cursor.execute(DUPLICATE_APPS)
    rows = cursor.fetchall()
    if not rows:
        return []
    return [
        "More than one approved app for the whole server on one platform. In the current app's control panel "
        "(/control/, native app registrations), revoke all of them but the one your app uses:",
        *(f"  {platform} / {environment}: registration {pk}, app {app_id}" for platform, environment, pk, app_id in rows),
    ]


def old_archive_problems(cursor):
    cursor.execute(OLD_ARCHIVE_PARTS)
    count = cursor.fetchone()[0]
    if not count:
        return []
    return [
        f"{count} record(s) of per-space parts in old backup archives. This release cannot keep them, and the "
        "current app cannot remove them. Stop here: nothing is changed and the current release keeps running. "
        "Report this to the project before you update again.",
    ]
