# machines

## Owns

Machines and machine types, who may operate them, certifications, use and supervised sessions, consumables, and the
job queue that also runs 3D printing.

Entry points for other apps: `service_workflow`, `status_tracking.change_status`, `booking_gate`.

## Main models

`Machine`, `MachineType`, `MachineServiceRequest`, `MachineConsumablePool`, `CertificationType`, `MachineConsumable`,
`MachineSession`, `ServiceQueue`, `SupervisedSession`, `MachineJobBatch`, `MachineTypeConsumable`,
`MachineUsageEntry`. The app has 40 models in all; these are the ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspaces/{makerspace_id}/machine-types` | 9 | decided in the view, by space, record or role: see [views_consumable_profiles.py](views_consumable_profiles.py), [views_consumable_stock.py](views_consumable_stock.py), [views_intake.py](views_intake.py) and 1 more |
| `/api/v1/public/{makerspace_slug}/machine-service` | 4 | decided in the view, by space, record or role: see [views_public_printer_service.py](views_public_printer_service.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/machine-type-templates` | 3 | decided in the view, by space, record or role: see [views_consumable_profiles.py](views_consumable_profiles.py) |
| `/api/v1/member/machines` | 3 | decided in the view, by space, record or role: see [views_sessions_member.py](views_sessions_member.py), [views_supervised.py](views_supervised.py) |
| `/api/v1/public/{makerspace_slug}/machine-jobs` | 3 | decided in the view, by space, record or role: see [views_jobs.py](views_jobs.py) |
| `/api/v1/public/{makerspace_slug}/machines` | 3 | public |
| `/api/v1/admin/machines/{pk}/tagout` | 2 | decided in the view, by space, record or role: see [views_tagout.py](views_tagout.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/machine-materials` | 2 | decided in the view, by space, record or role: see [views_materials.py](views_materials.py) |
| `/api/v1/member/supervised-sessions/{pk}/supervisees` | 2 | decided in the view, by space, record or role: see [views_supervised.py](views_supervised.py) |
| `/api/v1/admin/machine-service-report` | 1 | superadmin |
| `/api/v1/admin/makerspace/{makerspace_id}/machine-service-report` | 1 | staff with `MANAGE_MACHINES` |
| `/api/v1/admin/makerspaces/{makerspace_id}/machine-jobs` | 1 | decided in the view, by space, record or role: see [views_job_consumables.py](views_job_consumables.py) |

25 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `sweep_job_flow_task` | every 15 minutes |
| `sweep_machine_sessions_task` | every 5 minutes |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `machines`, `machine_service`.
- Switches under those modules: `payments.machines`, `charges.machines`, `notifications.delegated_recipients`,
`machines.certifications`, `machines.certification_reminders`, `maintenance.reminders`, `machines.public_detail`,
`machines.material_catalogue`, `machines.structured_intake`, `maintenance.meters`, `maintenance.calendar_feed`,
`machines.job_requests` and 8 more in the capability definitions of `makerspaces`.
- Settings read: `EVIDENCE_URL_TTL_SECONDS`, `MACHINE_DOC_ALLOWED_EXT`, `MACHINE_DOC_ALLOWED_MIME`,
`MACHINE_DOC_MAX_BYTES`, `PRINT_ALLOWED_MODEL_EXT`, `PRINT_ALLOWED_MODEL_MIME`, `PRINT_ALLOWED_SCREENSHOT_EXT`,
`PRINT_ALLOWED_SCREENSHOT_MIME`, `PRINT_UPLOAD_MAX_BYTES`, `PUBLIC_MACHINE_SEARCH_NAME_ONLY`,
`STORAGE_CAPABILITIES_FILE`; also the shared `AWS_` storage settings. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `MAX_AUTO_REQUEUES` (2), `MAX_CHOICES` (100), `MAX_CONSUMABLES` (30), `MAX_ENTRIES` (32),
`MAX_NOTES` (10,000), `MAX_RESULTS` (20), `MIN_QUERY` (2), `BATCH` (200), `EXPIRY_WARNING_DAYS` (7), `KEEP_PLACE_DAYS`
(3).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `bookings`, `core`, `devices`, `encryption`, `events`, `evidence`,
`forms_quiz`, `groupings`, `hardware_requests`, `integrations`, `inventory`, `maintenance`, `maker_formats`,
`makerspaces`, `managed_hosting`, `notifications`, `operations`, `payments`, `presence`, `procurement`,
`separability`, `tenant_migration`, `warranty`.

## Called by

`accounts`, `admin_api`, `apiclients`, `audit`, `bookings`, `card_designs`, `devices`, `events`, `forms_quiz`,
`groupings`, `hardware_requests`, `integrations`, `inventory`, `maintenance`, `makerspaces`, `managed_hosting`,
`notifications`, `operations`, `payments`, `presence`, `procurement`, `shop`, `tenant_migration`, `warranty`.

## When its module is off

With `machines`, `machine_service` off for a space, the matching routes answer 404 with the code `module_disabled` and
the screens disappear. Stored rows stay and come back when the module is switched on again. The app cannot be left out
of a deployment (machines, printing and machine service share one app).

## Tests

`backend/tests/machines/`.

Run them with `./scripts/dev.sh test --area lending`.
