# admin_api

## Owns

The staff HTTP layer: the serializers, views and routes the React console calls for spaces, staff, members, inventory,
machine jobs, email templates and bulk imports. Business rules stay in the app that owns the data. The only table here
is `BulkImportJob`.

Entry points for other apps: none; other apps reuse its permission classes `IsActiveStaff` and `IsActiveSuperAdmin`.

## Main models

`BulkImportJob`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/machine-service/requests` | 19 | decided in the view, by space, record or role: see [views_machine_jobs.py](views_machine_jobs.py), [views_machine_service_actions.py](views_machine_service_actions.py), [views_machine_service_files.py](views_machine_service_files.py) and 1 more |
| `/api/v1/admin/platform` | 13 | superadmin |
| `/api/v1/admin/makerspace/{makerspace_id}/inventory` | 7 | decided in the view, by space, record or role: see [views_bulk.py](views_bulk.py), [views_bulk_sheet.py](views_bulk_sheet.py), [views_inventory_export.py](views_inventory_export.py) and 1 more |
| `/api/v1/admin/makerspace/{makerspace_id}/email-templates` | 6 | decided in the view, by space, record or role: see [views_email_templates_space.py](views_email_templates_space.py), [views_email_templates_types.py](views_email_templates_types.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/machine-service` | 6 | decided in the view, by space, record or role: see [views_machine_job_board.py](views_machine_job_board.py), [views_machine_jobs.py](views_machine_jobs.py), [views_machine_public_queue.py](views_machine_public_queue.py) and 2 more |
| `/api/v1/admin/users` | 6 | decided in the view, by space, record or role: see [views_users.py](views_users.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/member-units` | 5 | decided in the view, by space, record or role: see [views_member_units.py](views_member_units.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/staff-roles` | 5 | decided in the view, by space, record or role: see [views_staff_bulk.py](views_staff_bulk.py), [views_staff_roles.py](views_staff_roles.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/guest-passes` | 4 | decided in the view, by space, record or role: see [views_guest_invitations.py](views_guest_invitations.py), [views_guest_passes.py](views_guest_passes.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/join-requests` | 4 | decided in the view, by space, record or role: see [views_join_hold.py](views_join_hold.py), [views_member_register_bulk.py](views_member_register_bulk.py), [views_membership_desk.py](views_membership_desk.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/members` | 4 | decided in the view, by space, record or role: see [views_member_activity.py](views_member_activity.py), [views_member_privacy_requests.py](views_member_privacy_requests.py), [views_membership_erasure_import.py](views_membership_erasure_import.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/memberships` | 4 | decided in the view, by space, record or role: see [views_member_scope.py](views_member_scope.py), [views_member_unit_links.py](views_member_unit_links.py), [views_memberships.py](views_memberships.py) |

201 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `purge_expired_import_payloads` | daily at 04:10 UTC |

Started on demand by the app: `process_bulk_import_job`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `staff_admin` (core), `bulk_import`.
- Switches under those modules: `packs.import`, `loans.enabled`.
- Settings read: `ADMIN_USER_ACCESS_REAUTH_REQUIRED`, `PII_ENCRYPTION_DUAL_READ`, `PII_ENCRYPTION_ENABLED`,
`PLATFORM_DOMAIN_SUFFIX`, `PLATFORM_SETTINGS_REAUTH_REQUIRED`, `PLATFORM_SUBDOMAIN_AUTO_TLS`,
`PUBLIC_IMAGE_ALLOWED_MIME`, `PUBLIC_IMAGE_MAX_BYTES`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_IDS` (50), `MAX_IMPORT_COLUMNS` (100), `MAX_IMPORT_ROWS` (5,000), `MAX_IMPORT_UPLOAD_BYTES`
(5,242,880), `MAX_SEARCH_LENGTH` (200), `MAX_WORKBOOK_EXPANDED_BYTES` (104,857,600), `MAX_WORKBOOK_PARTS` (1,000).

## Calls

`accounts`, `apiclients`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`, `core`, `data_export`, `encryption`,
`events`, `evidence`, `forms_quiz`, `forms_schema`, `groupings`, `hardware_requests`, `integrations`, `inventory`,
`machines`, `maintenance`, `makerspaces`, `managed_hosting`, `member_answers`, `operations`, `organizations`,
`payments`, `presence`, `procurement`, `separability`, `shop`, `space_controls`, `tenant_migration`.

## Called by

`accounts`, `analytics`, `apiclients`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`, `data_export`,
`devices`, `encryption`, `event_reimbursements`, `events`, `evidence`, `forms_quiz`, `groupings`, `hardware_requests`,
`hosting_requests`, `id_programmes`, `integrations`, `inventory`, `machines`, `maintenance`, `makerspaces`,
`managed_hosting`, `notifications`, `operations`, `organizations`, `payments`, `payments_rail`, `presence`,
`procurement`, `separability`, `shop`, `space_controls`, `tenant_migration`, `warranty`.

## When its module is off

With `bulk_import` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. The app cannot be left out of a
deployment (the staff console API every module mounts into).

## Tests

`backend/tests/admin_api/`.

Run them with `./scripts/dev.sh test --area inventory`.
