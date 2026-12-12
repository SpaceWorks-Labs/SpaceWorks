# Repairs

## Route(s)

- `/admin/repairs`
- `/m/:slug/admin/repairs`

**Audience** Staff. Inventory, Machines, Bookings or space management, or `work_repairs`, `run_maintenance` or `set_service_state`. Eligible area capabilities follow `AREA_SWITCHES`. See the [console path rules](README.md#staff-console).

## What the page does

Triage issues and work orders, see assigned jobs and update service state when permitted. Loading, empty lists, failed requests and refused actions have separate states.

## What changed for 1.0.0 and why

- Repairs and technician tools were added so staff can manage reported problems and assignments (L16). `88fbdf77e`
- Repair photos load on demand and success text has clearer contrast. `9c770ca16`

## Backend it talks to

GET `/admin/makerspaces/:id/issues`, `/my-jobs` and `/service-state` under the same space path. Keys `repairKeys.list`, `repairKeys.mine` and `['service-state', id]`.

## Source

- [frontend/src/features/staff/repairs/RepairsPanel.tsx](../../frontend/src/features/staff/repairs/RepairsPanel.tsx)
