# tenant_migration

## Owns

Moving one space between servers: pairing, export, import, identity decisions, and the gate that stops writes on the
source while it moves.

Entry points for other apps: `gate_runtime.assert_write_allowed`.

## Main models

`MigrationReceipt`, `MigrationPairing`, `TenantImportJob`, `DisclosureClosureApproval`, `DeploymentSigningKey`,
`ExternalTenantReference`, `ImportIdentityDecision`, `MigratedOutHandoff`, `ReceiptConsumption`,
`SelfHostMoveRequest`, `SourceMigrationGate`, `TenantDumpCapture`. The app has 14 models in all; these are the ones
other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspace/{makerspace_id}/tenant-migration` | 11 | superadmin |
| `/api/v1/admin/platform/tenant-migrations/imports` | 9 | superadmin |
| `/api/v1/admin/platform` | 6 | superadmin |
| `/api/v1/admin/platform/selfhost-moves` | 5 | superadmin |
| `/api/v1/admin/makerspace/{makerspace_id}/selfhost-move-request` | 1 | staff with `MANAGE_MAKERSPACE` |
| `/api/v1/backups/selfhost-moves/{pk}/{token}` | 1 | public |
| `/control/tenant_migration/selfhostmoverequest/{pk}/run` | 1 | superadmin, in the Django admin |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. The actions are the ones the
view itself names; a service may check more. "Public" means no sign-in; such a route may still need a signed link, a
code or a key. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `cleanup_abandoned_import_objects_task` | hourly at minute 35 |
| `cleanup_expired_import_jobs_task` | hourly at minute 20 |
| `cleanup_refused_tenant_dump_artifacts_task` | hourly at minute 40 |
| `resume_expired_finalizing_import_jobs_task` | every 5 minutes |
| `sweep_tenant_migration_artifacts_task` | daily at 04:20 UTC |

Started on demand by the app: `run_migration_export_job_task`, `run_import_job_task`, `stage_import_job_task`,
`run_selfhost_move_export_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `pre_migrate`, `post_delete` of `TenantImportJob`.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `AUDIT_ATTESTATION_ANCHOR_BACKEND`, `BACKUP_AGE_RECIPIENT`, `BACKUP_DOWNLOAD_TTL_SECONDS`,
`BACKUP_OPS_DIR`, `BASE_DIR`, `CELERY_TASK_ALWAYS_EAGER`, `DATA_EXPORT_DEADLINE_SECONDS`,
`DATA_EXPORT_RETENTION_SECONDS`, `DEVICE_ATTESTATION_APPS`, `FREE_MAX_PROMOTION_BYTES`, `PII_ENCRYPTION_ENABLED`,
`PUBLIC_APP_BASE_URL`, `PUBLIC_IMAGE_BUCKET`, `SELFHOST_MOVE_ARTIFACT_RETENTION_DAYS`, `SPACEWORKS_DEPLOYMENT_MODE`,
`SPACEWORKS_DEPLOYMENT_PROFILE` and 7 more; also the shared `AWS_` storage settings. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `DEFAULT_CLEANUP_BATCH_SIZE` (100), `MAX_ARCHIVE_BYTES` (21,474,836,480),
`MAX_CALLBACK_TIMEOUT_SECONDS` (300), `MAX_FINALIZATION_ATTEMPTS` (20), `MAX_MEMBER_BYTES` (2,147,483,648),
`MAX_OUTER_MANIFEST_BYTES` (65,536), `MAX_QUERY_PARAMETERS` (60,000), `MAX_TRAILING_BYTES` (1,048,576),
`AGE_EXIT_TIMEOUT_SECONDS` (10), `CHUNK_MAX_BYTES` (8,388,608).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`, `core`, `data_export`,
`devices`, `encryption`, `event_reimbursements`, `events`, `evidence`, `hardware_requests`, `integrations`,
`inventory`, `machines`, `maintenance`, `makerspaces`, `notifications`, `operations`, `organizations`, `payments`,
`presence`, `procurement`, `separability`, `shop`, `space_controls`, `storage_capabilities`, `tenant_rls`, `warranty`.

## Called by

`accounts`, `admin_api`, `analytics`, `apiclients`, `audit`, `backup`, `bookings`, `card_designs`, `core`,
`data_export`, `devices`, `encryption`, `event_reimbursements`, `events`, `evidence`, `forms_quiz`, `groupings`,
`hardware_requests`, `hosting_requests`, `id_programmes`, `integrations`, `inventory`, `machines`, `maintenance`,
`makerspaces`, `managed_hosting`, `member_answers`, `notifications`, `openapi_contract`, `operations`,
`organizations`, `payments`, `payments_rail`, `presence`, `procurement`, `shop`, `space_controls`, `warranty`.

## When its module is off

A deployment can leave the app out completely by naming `tenant_migration` in `TOMBSTONED_APPS`: routes, admin pages
and schema entries go, while tables, migrations and purge plans stay.

## Tests

`backend/tests/tenant_migration/`.

Run them with `./scripts/dev.sh test --area tenant_migration`.
