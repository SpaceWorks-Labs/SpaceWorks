# Loan ledger

## Route(s)

- `/admin/ledger`
- `/m/:slug/admin/ledger`
- `/guest-admin/ledger`

**Audience** Staff. `view_inventory` with `loans.enabled`. Handover-only viewers get the read-only ledger and no export. See the [console path rules](README.md#staff-console).

## What the page does

See current and previous stock handovers and who holds an item. Filters and export appear where authorized. The ledger shows loading, empty results and read failures.

## What changed for 1.0.0 and why

- Long codes wrap in the ledger so the row remains readable on narrow screens. `8ca26a203`

## Backend it talks to

GET `/admin/makerspace/:id/ledger` or `/admin/ledger` for the aggregate view. Ledger keys are scoped to the space or aggregate view.

## Source

- [frontend/src/features/staff/panels/Ledger.tsx](../../frontend/src/features/staff/panels/Ledger.tsx)
