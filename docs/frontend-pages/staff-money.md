# Payments and refund cases

## Route(s)

- `/admin/payments`
- `/m/:slug/admin/payments`
- `/guest-admin/payments`
- `/admin/refunds`
- `/m/:slug/admin/refunds`

**Audience** Staff. Payments admits `view_finance`, `record_payment` or area charge owners. Handover is limited to loan charges or recording authority. Refund cases require finance or one of the subject actions in `staffAccess.ts`. See the [console path rules](README.md#staff-console).

## What the page does

Review charges and their scope, record settlements or open refund cases when authorized. Refund queues show status and permitted decisions. Each screen distinguishes loading, empty results, blocked actions and failed reads.

## What changed for 1.0.0 and why

- Ledger entries gained PDF receipts so staff can open the document for a charge. `7d93562ec`
- Payment and refund actions were hardened in the production pass so settlement and refund decisions keep their respective checks. `0d656825e`

## Backend it talks to

`/admin/makerspace/:id/payments`, `/refund-cases`, `/refund-policies` under that space, and payment or case actions. Keys `areaKeys.list` and `refundCaseKey`.

## Source

- [frontend/src/features/staff/PaymentsPanel.tsx](../../frontend/src/features/staff/PaymentsPanel.tsx)
- [frontend/src/features/staff/refunds/RefundQueue.tsx](../../frontend/src/features/staff/refunds/RefundQueue.tsx)
