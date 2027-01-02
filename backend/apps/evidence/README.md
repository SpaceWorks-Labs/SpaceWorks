# evidence

## Owns

Handover photos. Uploads land on a staging key, are checked and promoted once, and the row is then immutable.
Retention may later delete the file but never the row.

Entry points for other apps: `storage.finalize_upload`, `finalization.lock_evidence_for_attachment`,
`consumption.mark_consumed`.

## Main models

`EvidencePhoto`, `EvidenceAbandonedUploadReceipt`, `EvidenceObjectRetentionState`, `EvidenceRetentionPolicy`,
`EvidenceUploadFinalization`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspaces/{makerspace_id}/evidence-retention` | 2 | staff with `MANAGE_MAKERSPACE` |
| `/api/v1/admin/evidence/{pk}` | 1 | decided in the view, by space, record or role: see [views.py](views.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/uploads` | 1 | decided in the view, by space, record or role: see [views.py](views.py) |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A permission is named only when
every route in the row always asks for it; for the rest, the linked view decides. "Public" means no sign-in; such a
route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `cleanup_abandoned_evidence_uploads_task` | every 6 hours at minute 40 |
| `sweep_evidence_retention_task` | every 6 hours at minute 10 |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `evidence_uploads` (core).
- Settings read: `EVIDENCE_ABANDONED_UPLOAD_CLEANUP_ENABLED`, `EVIDENCE_ABANDONED_UPLOAD_RETENTION_DAYS`,
`EVIDENCE_ALLOWED_MIME`, `EVIDENCE_MAX_BYTES`, `EVIDENCE_OBJECT_EXPIRY_ENABLED`, `EVIDENCE_OBJECT_RETENTION_DAYS`,
`EVIDENCE_RETENTION_BATCH_SIZE`, `EVIDENCE_URL_TTL_SECONDS`, `PUBLIC_IMAGE_BUCKET`, `SPACEWORKS_DEPLOYMENT_PROFILE`,
`STORAGE_PRESIGN_METHOD`; also the shared `AWS_` storage settings. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_ABANDONED_UPLOAD_DAYS` (3,650), `MAX_RETENTION_DAYS` (3,650), `MIN_ABANDONED_UPLOAD_DAYS` (1),
`MIN_RETENTION_DAYS` (30), `FINALIZATION_POLL_SECONDS` (0.05), `FINALIZATION_WAIT_SECONDS` (5).

## Calls

`accounts`, `admin_api`, `audit`, `backup`, `core`, `hardware_requests`, `integrations`, `maker_formats`,
`makerspaces`, `managed_hosting`, `operations`, `payments`, `space_controls`, `storage_capabilities`,
`tenant_migration`.

## Called by

`accounts`, `admin_api`, `bookings`, `card_designs`, `devices`, `events`, `hardware_requests`, `id_programmes`,
`inventory`, `machines`, `maintenance`, `maker_formats`, `makerspaces`, `managed_hosting`, `operations`, `payments`,
`procurement`, `shop`, `tenant_migration`, `warranty`.

## When its module is off

The app cannot be left out of a deployment (immutable handover evidence).

## Tests

`backend/tests/evidence/`.

Run them with `./scripts/dev.sh test --area lending`.
