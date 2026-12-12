# Machines and machine-type views

## Route(s)

- `/admin/machines`
- `/m/:slug/admin/machines`
- `/admin/machines/:typeSegment`
- `/m/:slug/admin/machines/:typeSegment`
- `/admin/machines/:typeSegment/:view`
- `/m/:slug/admin/machines/:typeSegment/:view`
- `/admin/printing`
- `/m/:slug/admin/printing`
- `/admin/machine-service/requests/:id`
- `/m/:slug/admin/machine-service/requests/:id`

**Audience** Staff. `manage_machines` or `manage_printing`, with `machines`. Machine type scope and individual work sections are checked separately. Printing and machine-service paths are legacy aliases. See the [console path rules](README.md#staff-console).

## What the page does

See machines by type, open details and manage available job, queue, maintenance and configuration views. Controls follow the machine type and feature switches. The page handles an empty machine list, loading and refused or failed work.

## What changed for 1.0.0 and why

- The common machine-job flow included a staff board so an operator can review requests across machine types (L12a). `cea95624e`
- The board gained an at-risk pill, reordering and file preview to help staff prioritize and inspect jobs (#141, #142). `cd7788961`

## Backend it talks to

Machine and type list clients, job board and queue endpoints, and `/admin/machines/:machineId/consumables`. Keys include `machineKeys.list`, `machineKeys.types` and `['machine-job-board', id]`.

## Source

- [frontend/src/features/staff/panels/MachinesPanel.tsx](../../frontend/src/features/staff/panels/MachinesPanel.tsx)
- [frontend/src/features/staff/staffTabMachineTypes.ts](../../frontend/src/features/staff/staffTabMachineTypes.ts)
