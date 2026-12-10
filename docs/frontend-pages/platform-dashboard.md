# Platform dashboard and overview

## Route(s)

- `/admin/platform-dashboard`

**Audience** Platform superadmin. Multi-space console. Opens without selecting a space. See the [console path rules](README.md#staff-console).

## What the page does

View platform health and cross-space work counts, inspect problems and jump to a space. The overview includes per-area and per-space totals and exports where offered. Loading and failed data have their own states.

## What changed for 1.0.0 and why

- The overview added domain and space totals, amounts by currency and CSV export (#183A). `b5cac126f`
- Directory-hidden spaces are excluded by default with a toggle to include them (#183A). `9644b16a2`
- Platform problem links now take the operator to the relevant issue. `25eb91d06`
- Per-space rows can open the corresponding reports using the space hint, so operators can drill into the place represented by each row (#183A). `f3576ebcb`

## Backend it talks to

`/admin/platform/dashboard`, `/admin/platform/problems`, `/admin/platform/overview`, `/admin/platform/queues` and `/admin/platform/insights/`. Keys include `['platform-dashboard']` and `platform-insights`.

## Source

- [frontend/src/features/staff/eventProgramme/PlatformProgrammeDashboard.tsx](../../frontend/src/features/staff/eventProgramme/PlatformProgrammeDashboard.tsx)
- [frontend/src/features/staff/PlatformDashboardPanel.tsx](../../frontend/src/features/staff/PlatformDashboardPanel.tsx)
