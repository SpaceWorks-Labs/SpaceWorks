# operations

## Owns

Day-to-day running and reporting: the report registry and exports, dashboards, ledgers of stock movement, containers,
stocktakes, transfers, QR batches, reminders, platform health checks, and the scheduler used without Celery beat.

Entry points for other apps: `report_registry.report_definition`, `services_transfers.apply_stock_transfer`.

## Main models

`StocktakeSession`, `QrPrintBatch`, `StockTransfer`, `CloudEmailBudgetAccount`, `CloudObjectAccount`,
`InventoryAdjustment`, `ReportSchedule`, `StocktakeLine`, `AssetGenerationReceipt`, `CloudEmailReservation`,
`CloudObjectReservation`, `CloudObjectUsageReceipt`. The app has 31 models in all; these are the ones other tables
refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspace/{makerspace_id}/analytics` | 18 | decided in the view, by space, record or role: see [views_reports.py](views_reports.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/reports` | 7 | decided in the view, by space, record or role: see [views_report_export_jobs.py](views_report_export_jobs.py), [views_reports.py](views_reports.py) |
| `/api/v1/admin/platform/analytics/makerspaces/{makerspace_id}/reports` | 7 | superadmin |
| `/api/v1/admin/reports` | 7 | superadmin |
| `/api/v1/admin/platform` | 4 | superadmin |
| `/api/v1/admin/makerspace/{makerspace_id}/problem-reports` | 3 | decided in the view, by space, record or role: see [views_problem_reports.py](views_problem_reports.py) |
| `/api/v1/admin/ledger` | 2 | superadmin |
| `/api/v1/admin/makerspace/{makerspace_id}/dashboard` | 2 | decided in the view, by space, record or role: see [views_attention.py](views_attention.py), [views_dashboard_api.py](views_dashboard_api.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/ledger` | 2 | staff with `VIEW_INVENTORY` |
| `/api/v1/admin/makerspace/{makerspace_id}/related-facts` | 2 | decided in the view, by space, record or role: see [views_related_facts.py](views_related_facts.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/stocktake-schedules` | 2 | decided in the view, by space, record or role: see [views_stocktake_discipline.py](views_stocktake_discipline.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/saved-report-views` | 2 | decided in the view, by space, record or role: see [views_report_views.py](views_report_views.py) |

49 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `finalize_report_rollups_task` | daily at 01:00 UTC |
| `run_platform_problem_checks_task` | every 15 minutes |
| `run_reminder_sweep_task` | every 5 minutes |
| `run_report_schedules_task` | every 15 minutes |
| `sweep_membership_admissions_task` | every 5 minutes |

Started on demand by the app: `installer_roundtrip`, `refresh_storage`, `sample_storage`, `cleanup_staging`,
`compute_platform_overview_task`, `run_report_export_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `task_success`, `task_failure`, model save and delete signals, `post_save` of
`EmailLog`.

## Settings, module and capability keys

- Module keys: `containers`, `stock_transfers`, `stocktake`, `reports`, `qr_print_batches`.
- Switches under those modules: `reports.saved_views`, `loans.kit_checklist`, `stocktake.discipline`,
`reports.event_pdf`, `reports.event_exports`.
- Settings read: `AUDIT_ATTESTATION_RETENTION_DAYS`, `AUDIT_ATTESTATION_S3_OBJECT_LOCK_MODE`, `CELERY_BEAT_SCHEDULE`,
`CELERY_BROKER_URL`, `CELERY_TASK_ALWAYS_EAGER`, `CELERY_TASK_DEFAULT_QUEUE`, `CLOUD_PROGRAMMES`, `CLOUD_SCHEDULER`,
`CLOUD_TASK_PROFILE`, `DATABASE_CONNECTION_MODE`, `FREE_DB_CAP_BYTES`, `FREE_EMAIL_ACCOUNTS`,
`FREE_EMAIL_ACCOUNT_KEY`, `FREE_EMAIL_DAILY_CAP`, `FREE_EMAIL_MONTHLY_CAP`, `FREE_MAX_PROMOTION_BYTES` and 25 more;
also the shared `AWS_` storage settings. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `DEFAULT_DAYS` (30), `DEFAULT_REPORT_LIMIT` (100), `MAX_ARCHIVE_FILES` (512),
`MAX_AUDIT_EXPORT_ROWS` (10,000), `MAX_BULK_ITEMS` (200), `MAX_CUSTOM_DAYS` (3,660), `MAX_LENGTH` (50,000),
`MAX_LOGICAL_BYTES` (2,097,152), `MAX_OBJECTS` (4), `MAX_ORGANIZATION_SCOPE_SPACES` (25).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`, `core`, `data_export`,
`devices`, `encryption`, `event_reimbursements`, `events`, `evidence`, `forms_quiz`, `groupings`, `hardware_requests`,
`integrations`, `inventory`, `machines`, `maintenance`, `makerspaces`, `managed_hosting`, `notifications`,
`openapi_contract`, `organizations`, `payments`, `presence`, `procurement`, `separability`, `shop`, `space_controls`,
`storage_capabilities`, `tenant_migration`, `tenant_rls`, `warranty`.

## Called by

`accounts`, `admin_api`, `apiclients`, `audit`, `backup`, `bookings`, `card_designs`, `data_export`, `devices`,
`encryption`, `event_reimbursements`, `events`, `evidence`, `forms_quiz`, `hardware_requests`, `integrations`,
`inventory`, `machines`, `maintenance`, `makerspaces`, `managed_hosting`, `member_answers`, `notifications`,
`payments`, `presence`, `procurement`, `shop`, `space_controls`, `storage_capabilities`, `tenant_migration`.

## When its module is off

With `containers`, `stock_transfers`, `stocktake`, `reports`, `qr_print_batches` off for a space, the matching routes
answer 404 with the code `module_disabled` and the screens disappear. Stored rows stay and come back when the module
is switched on again. The app cannot be left out of a deployment (reports, reminders, the scheduler and the platform
overview).

## Tests

`backend/tests/operations/`.

Run them with `./scripts/dev.sh test --area inventory`.
