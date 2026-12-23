# backup

## Owns

Encrypted backups of the whole deployment and of single spaces, offsite copies, restore, restore drills and the gate
that closes the API during a restore.

Entry points for other apps: `backup_control` (used by the host scripts).

## Main models

`BackupArchive`, `BackupDestination`, `BackupRun`, `RestoreOperation`, `BackupArtifactLedger`,
`BackupArtifactComponent`, `BackupDestinationUpload`, `BackupKeyFingerprint`, `BackupLease`, `BackupRunCoverage`,
`DeploymentDatabaseIdentity`, `DeploymentRecoveryState`. The app has 21 models in all; these are the ones other tables
refer to most.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/admin/platform` | 8 | no staff action named in the view |
| `/api/v1/admin/platform/backup-destinations` | 4 | no staff action named in the view |
| `/api/v1/admin/space-restores` | 3 | no staff action named in the view |
| `/api/v1/admin/platform/restores` | 2 | no staff action named in the view |
| `/control/makerspaces/makerspace` | 2 | no staff action named in the view |
| `/api/v1/admin/backups` | 1 | no staff action named in the view |
| `/api/v1/admin/makerspace/{makerspace_id}/backup-status` | 1 | `MANAGE_MAKERSPACE` |
| `/api/v1/admin/makerspace/{makerspace_id}/backups` | 1 | no staff action named in the view |
| `/api/v1/admin/makerspace/{makerspace_id}/restores` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/backups` | 1 | no staff action named in the view |
| `/api/v1/backups/download` | 1 | no staff action named in the view |
| `/api/v1/recovery` | 1 | no staff action named in the view |

4 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A route without a staff action is public, belongs to the signed-in person, is superadmin-only, or checks
its authority deeper in a service: read the view.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `cleanup_expired_restore_rollbacks_task` | daily at 04:05 UTC |
| `purge_expired_backup_archives_task` | daily at 03:55 UTC |
| `push_offsite_backups_task` | every 5 minutes |
| `reconcile_backup_artifacts_task` | every 5 minutes |
| `reencrypt_archives_task` | every 10 minutes |
| `resume_space_restores_task` | every 5 minutes |
| `run_restore_drill_task` | hourly at minute 20 |
| `scheduled_deployment_backup_task` | daily at 02:00 UTC |
| `scheduled_space_backups_task` | cron `*/10 1-7 * * *` |

Started on demand by the app: `run_backup_archive_task`, `run_restore_drill_now_task`,
`rehydrate_backup_archive_task`, `space_archive_key_task`, `run_space_restore_preview_task`,
`run_space_restore_apply_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `BACKUP_AGE_RECIPIENT`, `BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY`, `BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY`,
`BACKUP_DECISION_SECONDS`, `BACKUP_DOWNLOAD_TTL_SECONDS`, `BACKUP_LEASE_SECONDS`, `BACKUP_OPS_DIR`,
`BACKUP_PRESIGN_DRAIN_SECONDS`, `BACKUP_PRODUCER_CAPABILITY_MARKER_PATH`, `BACKUP_PRODUCER_ENTRYPOINT_PATH`,
`BACKUP_PRODUCER_MIGRATIONS_DIR`, `BACKUP_PRODUCER_PRIVILEGED_SCRIPTS_DIR`, `CELERY_TASK_ALWAYS_EAGER`,
`DATABASE_CONNECTION_MODE`, `EVENT_STATION_PIN_PEPPER`, `FREE_MAX_PROMOTION_BYTES` and 10 more; also the shared `AWS_`
storage settings. Meanings are in the [environment reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `MAX_DESCENT_BYTES` (16,777,216), `MAX_DESCENT_ROWS` (5,000), `MAX_OID` (4,294,967,295),
`MAX_REQUEST_BYTES` (65,536), `MAX_SYSTEM_IDENTIFIER` (18,446,744,073,709,551,615), `BACKOFF_BASE_SECONDS` (300),
`BACKOFF_CAP_SECONDS` (21,600), `BATCH` (5), `CHUNK_SIZE` (1,048,576), `CLAIM_SECONDS` (21,600).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `core`, `data_export`, `devices`, `encryption`, `events`,
`integrations`, `inventory`, `makerspaces`, `notifications`, `operations`, `storage_capabilities`, `tenant_migration`,
`tenant_rls`.

## Called by

`accounts`, `admin_api`, `apiclients`, `audit`, `data_export`, `encryption`, `events`, `evidence`, `integrations`,
`makerspaces`, `operations`, `payments`, `space_controls`, `storage_capabilities`, `tenant_migration`, `tenant_rls`.

## When its module is off

The app cannot be left out of a deployment (backups, restore and the deployment recovery gate).

## Tests

`backend/tests/backup/`.

Run them with `./scripts/dev.sh test --area backup`.
