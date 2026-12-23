# tenant_rls

## Owns

The database backstop for tenant scoping: PostgreSQL row-level security policies and the per-request setting they
read. Application permission checks still come first.

Entry points for other apps: the scope context and `rls_sync`.

## Main models

`FixedRoleScope`.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/control/row-level-security` | 1 | no staff action named in the view |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A route without a staff action
is public, belongs to the signed-in person, is superadmin-only, or checks its authority deeper in a service: read the
view.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives `connection_created`, `post_migrate`, `task_prerun`, `task_postrun`,
`setting_changed`.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `TENANT_RLS_MODE`, `TENANT_RLS_PROBE_ROLE`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

No numeric limits of its own.

## Calls

`audit`, `backup`, `data_export`, `makerspaces`.

## Called by

`accounts`, `analytics`, `backup`, `boxes`, `card_designs`, `core`, `encryption`, `events`, `hardware_requests`,
`integrations`, `makerspaces`, `notifications`, `operations`, `organizations`, `payments`, `tenant_migration`.

## When its module is off

The app cannot be left out of a deployment (the row-level-security backstop is never removed).

## Tests

`backend/tests/tenant_rls/`.

Run them with `./scripts/dev.sh test --area tenancy`.
