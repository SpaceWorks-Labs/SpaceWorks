# maintenance

## Owns

Issue reports, work orders and technicians, maintenance schedules and logs for machines, items and rooms, outages, and
safety incidents.

Entry points for other apps: `repairs.service_state.set_state`, `repairs.room_outages.refuse_if_blocked`.

## Main models

`IssueReport`, `TechnicianContact`, `Incident`, `MaintenanceLog`, `MaintenanceSchedule`, `SubjectMaintenanceSchedule`,
`WorkOrder`, `IncidentAction`, `IssueAssignment`, `IssueEvent`, `IssuePhoto`, `MaintenanceCalendarFeed`. The app has
19 models in all; these are the ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/maintenance/schedules` | 3 | decided in the view, by space, record or role: see [views_maintenance.py](repairs/views_maintenance.py), [views_schedules.py](views_schedules.py) |
| `/api/v1/member/issues` | 3 | decided in the view, by space, record or role: see [views_member.py](repairs/views_member.py) |
| `/api/v1/admin/maintenance/log-documents` | 2 | decided in the view, by space, record or role: see [views_documents.py](views_documents.py) |
| `/api/v1/admin/maintenance/logs` | 2 | decided in the view, by space, record or role: see [views_documents.py](views_documents.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/issues` | 2 | decided in the view, by space, record or role: see [views_issues.py](repairs/views_issues.py), [views_staff.py](repairs/views_staff.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/machines` | 2 | decided in the view, by space, record or role: see [views_logs.py](views_logs.py), [views_schedules.py](views_schedules.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/maintenance` | 2 | decided in the view, by space, record or role: see [views_feed.py](views_feed.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/room-outages` | 2 | decided in the view, by space, record or role: see [views_maintenance.py](repairs/views_maintenance.py), [views_outage_impact.py](repairs/views_outage_impact.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/technicians` | 2 | decided in the view, by space, record or role: see [views_contacts.py](repairs/views_contacts.py) |
| `/api/v1/public/{makerspace_slug}/issues` | 2 | public |
| `/api/v1/admin/incident-actions/{pk}` | 1 | decided in the view, by space, record or role: see [views.py](incidents/views.py) |
| `/api/v1/admin/incidents/{pk}` | 1 | decided in the view, by space, record or role: see [views.py](incidents/views.py) |

34 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Capability keys: `machines.maintenance`, `machines.repairs`, `machines.issue_reporting`, `inventory.maintenance`,
`inventory.repairs`, `inventory.issue_reporting`, `bookings.room_maintenance`, `bookings.room_repairs`,
`bookings.issue_reporting`, `inventory.maintenance_reminders`, `bookings.room_maintenance_reminders`,
`safety.incidents`.
- Settings read: `EVIDENCE_MAX_BYTES`, `EVIDENCE_URL_TTL_SECONDS`, `MACHINE_DOC_ALLOWED_EXT`,
`MACHINE_DOC_ALLOWED_MIME`, `MACHINE_DOC_MAX_BYTES`, `STORAGE_CAPABILITIES_FILE`; also the shared `AWS_` storage
settings. Meanings are in the [environment reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_AGE` (3,600), `MAX_CONTACTS` (10), `MAX_PER_STEP` (6), `MAX_ROWS` (200), `LEAD_DAYS` (1),
`OPENING_DESCRIPTION_LIMIT` (4,000).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `bookings`, `boxes`, `core`, `encryption`, `events`, `evidence`,
`hardware_requests`, `integrations`, `inventory`, `machines`, `maker_formats`, `makerspaces`, `operations`,
`payments`, `presence`, `procurement`, `separability`, `space_controls`, `tenant_migration`.

## Called by

`admin_api`, `audit`, `bookings`, `boxes`, `events`, `hardware_requests`, `integrations`, `machines`, `makerspaces`,
`operations`, `presence`, `tenant_migration`.

## When its module is off

A capability key that is off answers 404 with the code `feature_disabled` in the same way. A deployment can leave the
app out completely by naming `maintenance` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while
tables, migrations and purge plans stay.

## Tests

`backend/tests/maintenance/`.

Run them with `./scripts/dev.sh test --area inventory`.
