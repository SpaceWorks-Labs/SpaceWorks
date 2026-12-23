# openapi_contract

## Owns

The rules for the published API schema: operation names, tags, component names and shared error responses. Not an
installed Django app.

Entry points for other apps: `schema.SpaceWorksAutoSchema`.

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
- Settings read: `HMAC_PROTECTED_PATH_PREFIXES`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

No numeric limits of its own.

## Calls

`apiclients`, `hardware_requests`, `tenant_migration`.

## Called by

`hardware_requests`, `operations`.

## When its module is off

This is a library, not a switchable module. It is always present.

## Tests

No folder of its own yet; the shared suites under `backend/tests/` cover it.

Run them with `./scripts/dev.sh test --area api_contract`.
