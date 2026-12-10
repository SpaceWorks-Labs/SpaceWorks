# Dashboard

## Route(s)

- `/admin/dashboard`
- `/m/:slug/admin/dashboard`
- `/guest-admin/dashboard`

**Audience** Staff. Handover-only actors, superadmins, or staff with dashboard actions in `getStaffAccess`. Tiles follow area scope. See the [console path rules](README.md#staff-console).

## What the page does

See work counts, links and setup steps for the areas you run. Counts link to the corresponding queues. Shows loading, no work, failed reads and setup progress where relevant.

## What changed for 1.0.0 and why

- The machine-job tiles now open the queue directly so staff land on the jobs counted by the tile. `417ed0b5b`
- The front-desk dashboard moved to the new layout alongside its work queues. `3d4117737`

## Backend it talks to

GET `/admin/makerspace/:id/dashboard` and `/admin/makerspace/:id/backup-status`. Keys `['dashboard', id]` and `['backup-status', id]`.

## Source

- [frontend/src/features/staff/panels/DashboardPanel.tsx](../../frontend/src/features/staff/panels/DashboardPanel.tsx)
