# tenant_rls

## Owns

The database backstop for tenant scoping: PostgreSQL row-level security policies and the per-request setting they
read. Application permission checks still come first.

Entry points for other apps: the scope context and `rls_sync`.

## Main models

`FixedRoleScope`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/control/row-level-security` | 1 | superadmin, in the Django admin |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. The actions are the ones the
view itself names; a service may check more. "Public" means no sign-in; such a route may still need a signed link, a
code or a key. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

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
