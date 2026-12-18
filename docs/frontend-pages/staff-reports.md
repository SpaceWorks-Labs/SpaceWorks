# Reports and accountability

## Route(s)

- `/admin/reports`
- `/m/:slug/admin/reports`
- `/admin/accountability`
- `/m/:slug/admin/accountability`

**Audience** Staff. Both require `reports`. Reports checks report-related actions and narrows the catalogue. Accountability also requires `loans.enabled` and admits `manage_members` or a non-handover `view_inventory` reader. See the [console path rules](README.md#staff-console).

## What the page does

Reports lists permitted definitions and metrics, with export or scheduling where eligible. Accountability shows overdue loans, problem reports and repeat issues. Authorized staff can triage or change access. Each view distinguishes an empty report from loading or failure.

## What changed for 1.0.0 and why

- Report availability follows module switches so the catalogue only offers reports the deployment can serve. `0d656825e`
- Report tables use readable words for their values. `7cbe4b0ab`

## Backend it talks to

GET `/admin/makerspace/:id/reports/catalog`. Reports and analytics reads under the makerspace or aggregate admin prefixes. Accountability uses problem reports and access mutations `/admin/users/:id/restrict` and `/restore-access`. Keys include `['report-catalog', id]` and `operations-report`.

## Source

- [frontend/src/features/staff/panels/OperationsReports.tsx](../../frontend/src/features/staff/panels/OperationsReports.tsx)
- [frontend/src/features/staff/panels/AccountabilityPanel.tsx](../../frontend/src/features/staff/panels/AccountabilityPanel.tsx)
