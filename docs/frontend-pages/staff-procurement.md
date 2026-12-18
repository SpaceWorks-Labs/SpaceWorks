# To buy and consumables

## Route(s)

- `/admin/to-buy`
- `/m/:slug/admin/to-buy`
- `/admin/consumables`
- `/m/:slug/admin/consumables`

**Audience** Staff. To buy admits `edit_inventory`, `manage_printing`, `manage_machines` or `manage_makerspace` with a matching area To-Buy capability. Consumables admits `view_inventory` or machine/printing access with `inventory.consumables`. See the [console path rules](README.md#staff-console).

## What the page does

Track purchases, vendors and reorder suggestions. The consumables list combines relevant stock and machine rows and can record use. Both show no rows, loading and failure separately.

## What changed for 1.0.0 and why

- Consumables, vendors and Mark bought were added so the order list reflects stock needs and completed purchases (L12b). `9e642a266`

## Backend it talks to

`/procurement/makerspace/:id/to-buy`, `/procurement/makerspace/:id/vendors` and `/admin/makerspace/:id/inventory/reorder-suggestions`. Consumables uses `/admin/makerspace/:id/consumables/:productId/use` and its equipment sources. Keys include `['procurement', id, status, term]` and `['reorder-suggestions', id, page]`.

## Source

- [frontend/src/features/staff/panels/ProcurementPanel.tsx](../../frontend/src/features/staff/panels/ProcurementPanel.tsx)
- [frontend/src/features/staff/panels/ConsumablesPanel.tsx](../../frontend/src/features/staff/panels/ConsumablesPanel.tsx)
