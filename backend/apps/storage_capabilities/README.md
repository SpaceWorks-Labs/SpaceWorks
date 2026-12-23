# storage_capabilities

## Owns

What the configured object storage can do, how that is proved, and the shared helpers for presigned uploads, promotion
and deletion. Not an installed Django app.

Entry points for other apps: the configuration, verification and presigning modules.

## Main models

None.

## API routes and permission actions

None.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `SPACEWORKS_DEPLOYMENT_MODE`, `SPACEWORKS_DEPLOYMENT_PROFILE`, `STORAGE_CAPABILITIES_FILE`,
`STORAGE_CAPABILITY_TTL_SECONDS`. Meanings are in the [environment reference](../../../docs/environment-reference.md).

## Constants

Its limits: `OBJECT_STREAM_CHUNK_BYTES` (1,048,576).

## Calls

`audit`, `backup`, `operations`.

## Called by

`audit`, `backup`, `devices`, `events`, `evidence`, `hardware_requests`, `inventory`, `makerspaces`, `operations`,
`tenant_migration`.

## When its module is off

This is a library, not a switchable module. It is always present.

## Tests

No folder of its own yet; the shared suites under `backend/tests/` cover it.

Run them with `./scripts/dev.sh test --area platform`.
