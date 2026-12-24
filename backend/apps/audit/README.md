# audit

## Owns

The append-only audit log, the authentication code on each row, signed batches of rows, and the checks that prove
nothing was changed.

Entry points for other apps: `services.record`, which every state change must call.

## Main models

`AuditSigningKey`, `AuditSigningKeyRotation`, `AuditBatch`, `AuditLog`, `AuditVerificationRun`, `AuditBatchLeaf`,
`AuditMacKey`, `AuditSigningKeyRotationEvent`, `AuditVerificationRunEvent`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspace/{makerspace_id}/audit-verifications` | 2 | staff with `VIEW_AUDIT` |
| `/api/v1/admin/makerspace/{makerspace_id}/activity` | 2 | decided in the view, by space, record or role: see [views_activity.py](views_activity.py) |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A permission is named only when
every route in the row always asks for it; for the rest, the linked view decides. "Public" means no sign-in; such a
route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `run_audit_attestation_task` | every 5 minutes |

Started on demand by the app: `run_audit_verification`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `post_save` of `LogEntry`, `post_save` of `Makerspace`.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `AUDIT_ATTESTATION_ANCHOR_BACKEND`, `AUDIT_ATTESTATION_DEPLOYMENT_ID`,
`AUDIT_ATTESTATION_HTTP_BEARER_TOKEN`, `AUDIT_ATTESTATION_HTTP_TIMEOUT`, `AUDIT_ATTESTATION_HTTP_URL`,
`AUDIT_ATTESTATION_RETENTION_DAYS`, `AUDIT_ATTESTATION_S3_ACCESS_KEY_ID`, `AUDIT_ATTESTATION_S3_BUCKET`,
`AUDIT_ATTESTATION_S3_ENDPOINT_URL`, `AUDIT_ATTESTATION_S3_OBJECT_LOCK_MODE`, `AUDIT_ATTESTATION_S3_PREFIX`,
`AUDIT_ATTESTATION_S3_REGION_NAME`, `AUDIT_ATTESTATION_S3_SECRET_ACCESS_KEY`, `AUDIT_MAC_MASTER_KEY`, `BASE_DIR`,
`SPACEWORKS_DEPLOYMENT_PROFILE`; also the shared `AWS_` storage settings. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `MAX_ANCHOR_READS` (2,760), `MAX_ATTEMPTS` (3), `MAX_BATCHES_PER_SCOPE` (4), `MAX_BATCH_ROWS`
(5,000), `MAX_CHAIN_BATCHES` (2,500), `MAX_EXPANDED_LEAVES` (50,000), `MAX_INTEGER` (9,223,372,036,854,775,807),
`MAX_ROTATIONS` (256), `MAX_ROWS` (10,000), `MIN_INTEGER` (-9,223,372,036,854,775,808).

## Calls

`accounts`, `admin_api`, `backup`, `core`, `encryption`, `hardware_requests`, `machines`, `maintenance`,
`makerspaces`, `operations`, `storage_capabilities`, `tenant_migration`.

## Called by

`accounts`, `admin_api`, `analytics`, `apiclients`, `backup`, `bookings`, `boxes`, `card_designs`, `data_export`,
`devices`, `encryption`, `event_reimbursements`, `events`, `evidence`, `forms_quiz`, `groupings`, `hardware_requests`,
`hosting_requests`, `id_programmes`, `integrations`, `inventory`, `machines`, `maintenance`, `makerspaces`,
`managed_hosting`, `member_answers`, `notifications`, `operations`, `organizations`, `payments`, `payments_rail`,
`presence`, `procurement`, `separability`, `shop`, `space_controls`, `storage_capabilities`, `tenant_migration`,
`tenant_rls`, `warranty`.

## When its module is off

The app cannot be left out of a deployment (append-only audit log).

## Tests

`backend/tests/audit/`.

Run them with `./scripts/dev.sh test --area audit`.
