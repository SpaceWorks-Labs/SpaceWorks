# separability

## Owns

Which optional apps this deployment ships. It keeps the list of removable apps, and it keeps purge plans and
personal-data mappings registered even after an app is switched off.

Entry points for other apps: `registry.runtime_active`, `registry.register_runtime_app`,
`registry.register_purge_plan`.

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
- Settings read: `TOMBSTONED_APPS`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

No numeric limits of its own.

## Calls

`accounts`, `admin_api`, `audit`, `bookings`, `core`, `encryption`, `events`, `makerspaces`.

## Called by

`accounts`, `admin_api`, `apiclients`, `bookings`, `card_designs`, `data_export`, `devices`, `encryption`,
`event_reimbursements`, `events`, `hardware_requests`, `id_programmes`, `integrations`, `inventory`, `machines`,
`maintenance`, `makerspaces`, `notifications`, `operations`, `organizations`, `payments`, `payments_rail`, `presence`,
`procurement`, `shop`, `tenant_migration`, `warranty`.

## When its module is off

The app cannot be left out of a deployment (this registry itself).

## Tests

`backend/tests/separability/`.

Run them with `./scripts/dev.sh test --area tenancy`.
