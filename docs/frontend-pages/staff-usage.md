# Space usage and limits

## Route(s)

- `/admin/usage`
- `/m/:slug/admin/usage`

**Audience** Space manager / superadmin. `manage_makerspace` or superadmin in a space workspace. See the [console path rules](README.md#staff-console).

## What the page does

Review quotas and consumption for the selected space. The screen distinguishes current usage, unavailable data and request failures.

## What changed for 1.0.0 and why

- Managed quotas gained consistent enforcement and storage accounting so operators can relate usage to limits (CX7). `e0081c667`

## Backend it talks to

GET `/admin/makerspace/:id/usage`. Key `['makerspace-usage', id]`.

## Source

- [frontend/src/features/staff/TenantUsagePanel.tsx](../../frontend/src/features/staff/TenantUsagePanel.tsx)
