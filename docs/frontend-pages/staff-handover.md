# Direct handout and pickups

## Route(s)

- `/admin/direct-handout`
- `/m/:slug/admin/direct-handout`
- `/guest-admin/direct-handout`
- `/admin/handover`
- `/m/:slug/admin/handover`
- `/guest-admin/handover`

**Audience** Staff. Direct handout requires `issue_direct_loan`, `loans.enabled` and `inventory.self_checkout` when tenant capabilities are loaded. Pickups requires `collect_service_request` or `manage_machines`, plus `machine_service`. See the [console path rules](README.md#staff-console).

## What the page does

Direct handout starts a loan from eligible stock, with borrower selection and evidence. Pickups lists ready machine jobs and offers collection or uncollected actions. Both show pending and failed steps, and pickup has an empty queue view.

## What changed for 1.0.0 and why

- Direct handout and job pickups moved to the front-desk layout so the issue, return and collection steps are easier to find. `3d4117737`
- Handover condition and action feedback were updated in the staff screen pass. `b9b84646d`

## Backend it talks to

POST `/admin/makerspace/:id/direct-loans` and `/admin/qr/resolve`. Pickups reads `/admin/makerspaces/:id/machine-service/requests?status=completed` and uses actions such as `/admin/machine-service/requests/:id/uncollected`. Key `['machine-service-handover', id]`.

## Source

- [frontend/src/features/staff/DirectLoans.tsx](../../frontend/src/features/staff/DirectLoans.tsx)
- [frontend/src/features/staff/panels/machine/HandoverConsole.tsx](../../frontend/src/features/staff/panels/machine/HandoverConsole.tsx)
