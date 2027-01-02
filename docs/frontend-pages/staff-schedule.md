# Schedule

## Route(s)

- `/admin/schedule`
- `/m/:slug/admin/schedule`

**Audience** Staff. `manage_makerspace`, `manage_bookings`, `manage_events`, `manage_machines`, `edit_inventory`, `view_inventory`, `work_repairs`, `run_maintenance` or `return_request`. The API filters layers by scope. See the [console path rules](README.md#staff-console).

## What the page does

See activity in a shared date range, with scoped layers for work such as bookings, events, jobs, maintenance and due loans. Empty periods, loading and request errors get separate feedback.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

GET `/admin/makerspace/:id/schedule?start=:date&end=:date`. Key `scheduleKey(makerspaceId, start, end)`.

## Source

- [frontend/src/features/staff/schedule/SchedulePanel.tsx](../../frontend/src/features/staff/schedule/SchedulePanel.tsx)
