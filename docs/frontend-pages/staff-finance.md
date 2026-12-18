# Finance

## Route(s)

- `/admin/finance`
- `/m/:slug/admin/finance`
- `/admin/finance/:view`
- `/m/:slug/admin/finance/:view`

**Audience** Staff. `view_finance`, `record_payment`, `edit_inventory`, `manage_bookings`, `manage_machines`, `manage_events` or `manage_shop`, and at least one Finance or Billing capability in `TAB_FEATURES`. The server scopes the views. See the [console path rules](README.md#staff-console).

## What the page does

See the allowed ledger and billing views. Available sections can include offline claims, confirmation, disputes or a collection sheet. Filters, empty results, loading and failed actions have visible feedback.

## What changed for 1.0.0 and why

- Finance gained a ledger API for recording expenses and receipts so those entries can be tracked together (L5). `7dd2066c1`
- Finance scrolling works by keyboard so rows can be reached without a pointer. `024a84fd8`

## Backend it talks to

GET `/admin/makerspace/:id/finance/access`, `/finance/summary` and `/finance/entries` under the same space path. The finance client also submits ledger entries and uses billing queue endpoints. Query families `financeKeys.access`, `financeKeys.summary` and `financeKeys.entries`.

## Source

- [frontend/src/features/finance/FinancePanel.tsx](../../frontend/src/features/finance/FinancePanel.tsx)
- [frontend/src/features/finance/financeApi.ts](../../frontend/src/features/finance/financeApi.ts)
