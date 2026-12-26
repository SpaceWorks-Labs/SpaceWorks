# core

## Owns

Small shared building blocks with no domain of their own: the one lock order for space rows, the boundary every tenant
write passes, safe number and size parsing, and schema steps that can run twice (`repeatable_migrations`). Not an
installed Django app.

Entry points for other apps: `lock_makerspaces`, `lock_domain_parent`, `makerspace_write_boundary`.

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
- Settings read: `PII_ENCRYPTION_ENABLED`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_BIGINT` (9,223,372,036,854,775,807), `FERNET_200_MAX_BYTES` (79), `FERNET_255_MAX_BYTES` (127).

## Calls

`encryption`, `makerspaces`, `space_controls`, `tenant_migration`, `tenant_rls`.

## Called by

`accounts`, `admin_api`, `analytics`, `apiclients`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`,
`data_export`, `devices`, `encryption`, `event_reimbursements`, `events`, `evidence`, `forms_schema`, `groupings`,
`hardware_requests`, `hosting_requests`, `id_programmes`, `integrations`, `inventory`, `machines`, `maintenance`,
`makerspaces`, `managed_hosting`, `member_answers`, `notifications`, `operations`, `organizations`, `payments`,
`payments_rail`, `presence`, `procurement`, `separability`, `shop`, `space_controls`, `tenant_migration`, `warranty`.

## When its module is off

This is a library, not a switchable module. It is always present.

## Tests

No folder of its own yet; the shared suites under `backend/tests/` cover it.

Run them with `./scripts/dev.sh test --area platform`.
