# Inventory

## Route(s)

- `/admin/inventory`
- `/m/:slug/admin/inventory`

**Audience** Staff. `view_inventory` and `loans.enabled`. Changes require `edit_inventory`. Unit QR and maintenance controls have separate feature checks. See the [console path rules](README.md#staff-console).

## What the page does

Find and inspect items, then edit stock or item metadata where permitted. Manage item options such as public visibility and see QR or maintenance controls when enabled. The list and editor show loading, empty results and write errors.

## What changed for 1.0.0 and why

- Unit QR, conversion and maintenance controls follow `asset_units` and `inventory.maintenance` so switched-off actions disappear (FE-2). `bcd5a7b38`
- Item pricing gained a per-item card and borrower preview so staff can see how a fee will be presented. `a8263a747`

## Backend it talks to

GET and POST `/admin/makerspace/:id/inventory`, PATCH `/admin/inventory/:id`, and POST `/admin/inventory/:id/adjust-quantity`. Keys include `['inventory', makerspaceId]`.

## Source

- [frontend/src/features/staff/panels/Inventory.tsx](../../frontend/src/features/staff/panels/Inventory.tsx)
- [frontend/src/features/staff/panels/InventoryWorkspace.tsx](../../frontend/src/features/staff/panels/InventoryWorkspace.tsx)
