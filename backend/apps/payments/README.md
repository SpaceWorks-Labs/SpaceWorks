# payments

## Owns

The permanent money ledger: what is owed, offline settlements and their receipts, refunds and refund cases, pricing
and tax, bills, donations and sponsors, payouts and finance reports. Money owed is recorded whether or not online
payment exists.

Entry points for other apps: `pricing.quote`, `ledger_api.record_expense`, `availability.charge_tracking_enabled`,
`availability.online_payments_enabled`, `services_refund_decisions.approve_case`.

## Main models

`Payment`, `EventPayoutObligation`, `EventPayeeRevision`, `ManualSettlement`, `PaymentDocument`, `Refund`,
`RefundCase`, `Sponsor`, `DonationCampaign`, `ReceiptUse`, `SponsorTier`, `DonationPledge`. The app has 56 models in
all; these are the ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspace/{makerspace_id}/payments` | 18 | decided in the view, by space, record or role: see [views_area_queue.py](views_area_queue.py), [views_pay_links.py](views_pay_links.py), [views_reconciliation.py](views_reconciliation.py) and 2 more |
| `/api/v1/admin/makerspace/{makerspace_id}/sponsors` | 15 | decided in the view, by space, record or role: see [views_sponsor_logo.py](donations/views_sponsor_logo.py), [views_sponsors.py](donations/views_sponsors.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/event-payouts` | 15 | decided in the view, by space, record or role: see [views_files.py](event_payouts/views_files.py), [views_finance.py](event_payouts/views_finance.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/donations` | 14 | decided in the view, by space, record or role: see [views_staff.py](donations/views_staff.py), [views_staff_area.py](donations/views_staff_area.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/finance` | 12 | decided in the view, by space, record or role: see [views_accounting_export.py](views_accounting_export.py), [views_event_linked_finance.py](views_event_linked_finance.py), [views_finance.py](views_finance.py) and 1 more |
| `/api/v1/admin/makerspace/{makerspace_id}/pricing` | 8 | decided in the view, by space, record or role: see [views_pricing.py](views_pricing.py), [views_pricing_discounts.py](views_pricing_discounts.py), [views_pricing_items.py](views_pricing_items.py) |
| `/api/v1/member/event-payouts` | 7 | decided in the view, by space, record or role: see [views_files.py](event_payouts/views_files.py), [views_member.py](event_payouts/views_member.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/billing` | 6 | decided in the view, by space, record or role: see [views_collection_sheet.py](views_collection_sheet.py), [views_tax.py](views_tax.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/refund-cases` | 4 | decided in the view, by space, record or role: see [views_refund_cases.py](views_refund_cases.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/requests` | 4 | decided in the view, by space, record or role: see [views_loan_charges.py](views_loan_charges.py) |
| `/api/v1/public/donation-links` | 4 | public |
| `/api/v1/public/{makerspace_slug}/donations` | 4 | decided in the view, by space, record or role: see [views_public.py](donations/views_public.py) |

37 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `issue_missing_bills_task` | every 5 minutes |
| `raise_pledges_task` | hourly at minute 7 |
| `rebuild_refund_cases_task` | hourly at minute 17 |
| `recover_finance_work_task` | every 5 minutes |
| `remind_perks_task` | daily at 06:17 UTC |
| `run_gateway_poll_task` | every 5 minutes |
| `sweep_retention_task` | daily at 03:55 UTC |

Started on demand by the app: `run_due_retention_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `EVENT_ASSET_CLAMAV_HOST`, `EVENT_ASSET_CLAMAV_PORT`, `EVENT_ASSET_SCAN_BACKEND`,
`EVENT_PAYOUT_TEMPLATE_CEILING`, `EVENT_PAYOUT_TENANT_POLICIES`, `EVENT_REIMBURSEMENT_EVENT_STORAGE_BYTES`,
`EVENT_REIMBURSEMENT_FILE_MAX_BYTES`, `EVENT_REIMBURSEMENT_MEMBER_STORAGE_BYTES`,
`EVENT_REIMBURSEMENT_PAYEE_PURGE_DAYS`, `EVENT_REIMBURSEMENT_RECEIPT_RETENTION_DAYS`, `EVIDENCE_MAX_BYTES`,
`PAYMENTS_STRICT_REFUND_WEBHOOK_BINDING`, `PUBLIC_APP_BASE_URL`, `PUBLIC_IMAGE_BUCKET`, `STRIPE_CONNECT_REDIRECT_URI`;
also the shared `AWS_` storage settings. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `DEFAULT_DAYS` (14), `MAX_BILLING_PDF_BYTES` (5,242,880), `MAX_BYTES` (10,485,760),
`MAX_EXEMPTIONS` (10), `MAX_LENGTH` (16), `MAX_LOGO_BYTES` (262,144), `MAX_MINOR` (9,000,000,000,000,000), `MAX_ROWS`
(200), `MAX_SOURCE_BYTES` (5,242,880), `ABANDONED_HOURS` (24).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `backup`, `bookings`, `core`, `encryption`, `event_reimbursements`,
`events`, `evidence`, `hardware_requests`, `integrations`, `inventory`, `machines`, `makerspaces`, `managed_hosting`,
`notifications`, `operations`, `organizations`, `payments_rail`, `procurement`, `separability`, `shop`,
`space_controls`, `tenant_migration`, `tenant_rls`.

## Called by

`accounts`, `admin_api`, `bookings`, `data_export`, `encryption`, `event_reimbursements`, `events`, `evidence`, `forms_schema`,
`hardware_requests`, `integrations`, `inventory`, `machines`, `maintenance`, `makerspaces`, `managed_hosting`,
`notifications`, `operations`, `payments_rail`, `presence`, `procurement`, `shop`, `tenant_migration`.

## When its module is off

The app cannot be left out of a deployment (the money LEDGER must stay readable and settleable (donations live here as
a capability)).

## Tests

`backend/tests/payments/`.

Run them with `./scripts/dev.sh test --area payments_ledger`.
