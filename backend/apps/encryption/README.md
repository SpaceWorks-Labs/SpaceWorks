# encryption

## Owns

Encryption of personal data at rest: the key for each space and account, the list of protected fields, search over
encrypted values, key rotation, and the fence that stops writes while keys change.

Entry points for other apps: `write_fence.assert_mapped_write_allowed`, `write_fence.lock_shared_pii_fences`.

## Main models

`SearchKeyGeneration`, `AccountPiiKey`, `KeyRotationJob`, `MakerspaceEncryptionKey`, `MakerspaceSearchKey`,
`PiiAccountWriteFence`, `PiiBlindIndex`, `PiiGlobalWriteFence`, `PiiMakerspaceWriteFence`, `RetiredPublishableKey`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/platform/spaces/{makerspace_id}/keys` | 3 | superadmin |
| `/api/v1/admin/makerspaces/{makerspace_id}/security` | 1 | decided in the view, by space, record or role: see [key_events.py](key_events.py) |
| `/control/makerspaces/makerspace` | 1 | superadmin, in the Django admin |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A permission is named only when
every route in the row always asks for it; for the rest, the linked view decides. "Public" means no sign-in; such a
route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `advance_key_jobs_task` | every minute |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `worker_process_init`, `post_delete`.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `ACCOUNT_PII_AWS_KMS_KEY_ID`, `ACCOUNT_PII_KEY_BROKER`, `ACCOUNT_PII_MASTER_KEY`,
`ACCOUNT_PII_MASTER_KEY_PREVIOUS`, `ACCOUNT_SAVED_DETAILS_ENABLED`, `PII_AWS_KMS_ENDPOINT_URL`, `PII_AWS_KMS_KEY_ID`,
`PII_AWS_KMS_REGION`, `PII_DEK_CACHE_TTL_SECONDS`, `PII_ENCRYPTION_DUAL_READ`, `PII_ENCRYPTION_ENABLED`,
`PII_KEY_BROKER`, `PII_MASTER_KEY`, `PII_MASTER_KEY_PREVIOUS`, `PII_SEARCH_HASH_KEY`,
`PUBLISHABLE_KEY_ROTATION_GRACE_HOURS`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_ATTEMPTS` (5), `BATCH` (200), `CANDIDATE_LIMIT` (250).

## Calls

`accounts`, `admin_api`, `audit`, `backup`, `core`, `events`, `integrations`, `makerspaces`, `notifications`,
`operations`, `payments`, `separability`, `tenant_migration`, `tenant_rls`.

## Called by

`accounts`, `admin_api`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`, `core`, `data_export`, `devices`,
`event_reimbursements`, `events`, `forms_quiz`, `hardware_requests`, `id_programmes`, `integrations`, `inventory`,
`machines`, `maintenance`, `makerspaces`, `member_answers`, `notifications`, `operations`, `payments`, `separability`,
`shop`, `tenant_migration`.

## When its module is off

The app cannot be left out of a deployment (scoped PII keys; tombstoning would strand ciphertext).

## Tests

`backend/tests/encryption/`.

Run them with `./scripts/dev.sh test --area tenancy`.
