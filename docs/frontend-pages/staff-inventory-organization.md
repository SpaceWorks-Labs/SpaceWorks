# Categories and repair shelf

## Route(s)

- `/admin/categories`
- `/m/:slug/admin/categories`
- `/admin/to-be-fixed`
- `/m/:slug/admin/to-be-fixed`

**Audience** Staff. `edit_inventory` and `loans.enabled`. See the [console path rules](README.md#staff-console).

## What the page does

Maintain catalogue categories and see items on the repair shelf. The shelf separates stock needing attention from problem reports. Mutation failures and empty lists have separate feedback.

## What changed for 1.0.0 and why

- The repair shelf was updated with the other staff screens so the state of stock needing attention is visible. `b9b84646d`

## Backend it talks to

`/admin/makerspace/:id/categories`, `/admin/categories/:id`, `/admin/inventory/:id/needs-fix` and the problem-report list. Key `['problem-reports', id, page]`.

## Source

- [frontend/src/features/staff/panels/Categories.tsx](../../frontend/src/features/staff/panels/Categories.tsx)
- [frontend/src/features/staff/panels/NeedsFixTab.tsx](../../frontend/src/features/staff/panels/NeedsFixTab.tsx)
