# Move a space

## Route(s)

- `/admin/tenant-migration`
- `/m/:slug/admin/tenant-migration`

**Audience** Platform superadmin. Superadmin only. Requires the shipped `tenant_migration` app and the selected space for its export controls. See the [console path rules](README.md#staff-console).

## What the page does

Inspect the disclosure scope, review pairings or approvals, and follow an export or import job. Pending operations, refusals and failures are visible.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

`/admin/makerspace/:id/tenant-migration` handles source disclosure and exports. `/admin/platform/tenant-migrations` handles pairings and imports. Query families `tenantMigrationKeys.closure`, `pairings`, `approvals`, `exports` and `imports`.

## Source

- [frontend/src/features/staff/TenantMigrationPanel.tsx](../../frontend/src/features/staff/TenantMigrationPanel.tsx)
- [frontend/src/features/staff/tenantMigrationApi.ts](../../frontend/src/features/staff/tenantMigrationApi.ts)
