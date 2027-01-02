# Areas and add-ons

## Route(s)

- `/admin/modules`
- `/m/:slug/admin/modules`

**Audience** Space manager / superadmin. `manage_makerspace` or superadmin. Managed installation and removal have additional server checks. See the [console path rules](README.md#staff-console).

## What the page does

See enabled areas and add-ons, inspect dependencies and apply authorized toggles. Loading, failed changes and blocked operations are visible.

## What changed for 1.0.0 and why

- Module and uninstall guards were tightened so an unavailable or protected operation is refused (FP2-B). `05fe8a131`

## Backend it talks to

Space settings at `/admin/makerspaces/:id` and module and feature configuration calls in the modules client. Key `['makerspace-settings', id]`.

## Source

- [frontend/src/features/staff/ModulesPanel.tsx](../../frontend/src/features/staff/ModulesPanel.tsx)
