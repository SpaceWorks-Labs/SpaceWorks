# Data export

## Route(s)

- `/admin/data-export`
- `/m/:slug/admin/data-export`

**Audience** Space manager / superadmin. `manage_makerspace` or superadmin. The export endpoint checks the space and the intended data scope. See the [console path rules](README.md#staff-console).

## What the page does

Request an export, see its progress and download when ready. The list shows no jobs and distinguishes running or failed jobs from a failed list fetch.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

`/admin/makerspace/:id/data-exports` with per-job status and download. Key `['data-exports', id]`.

## Source

- [frontend/src/features/staff/DataExportsPanel.tsx](../../frontend/src/features/staff/DataExportsPanel.tsx)
