# data_export

## Owns

What happens to every stored field when data leaves the system. It classifies each model and field, runs the space
export and the member's own export, and serves the finished archives.

Entry points for other apps: the classification registry (every new model must be added to it).

Two fidelities share one registry:

- **`REDACTED`** is the readable export. It replaces audit metadata and leaves out free-text form answers,
  private answers of any type (their question stays, decision 2329) and operator-written JSON settings. It does **not** remove member details: the names, emails and phone numbers stored on
  the space's own rows are exported in plain text, because a Space Manager may read them. Tax numbers, payee
  details and prize-claim details are left out. Never treat it as free of personal data.
- **`PORTABLE`** is the archive a space move uses. It keeps those settings and the account email and phone.

Neither carries credentials, platform authority, groups or permissions. For accounts outside the space's own rows,
`REDACTED` gives only `id` and `username`. A field nobody classified falls through to `Emitted()`, so classify every new
one.

## Main models

`DataExportJob`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspace/{makerspace_id}/data-exports` | 3 | staff with `MANAGE_MAKERSPACE` |
| `/api/v1/member/makerspaces/{makerspace_id}/account` | 3 | decided in the view, by space, record or role: see [subject_views.py](subject_views.py) |
| `/api/v1/data-exports/download` | 1 | public |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A permission is named only when
every route in the row always asks for it; for the rest, the linked view decides. "Public" means no sign-in; such a
route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `purge_expired_exports_task` | daily at 03:45 UTC |
| `sweep_subject_exports_task` | hourly at minute 15 |

Started on demand by the app: `run_subject_export_task`, `run_data_export_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `post_delete` of `DataExportJob`.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `CELERY_BEAT_SCHEDULE`, `DATA_EXPORT_CONCEAL_FORBIDDEN`, `DATA_EXPORT_DEADLINE_SECONDS`,
`DATA_EXPORT_DOWNLOAD_TTL_SECONDS`, `DATA_EXPORT_PAGE_SIZE`, `DATA_EXPORT_RETENTION_SECONDS`; also the shared `AWS_`
storage settings. Meanings are in the [environment reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_PORTABLE_CSV_FIELD_CHARS` (67,108,864).

## Calls

`accounts`, `admin_api`, `audit`, `backup`, `core`, `encryption`, `hardware_requests`, `makerspaces`, `operations`,
`payments`, `presence`, `separability`, `space_controls`, `tenant_migration`.

## Called by

`accounts`, `admin_api`, `backup`, `makerspaces`, `operations`, `tenant_migration`, `tenant_rls`.

## When its module is off

The app cannot be left out of a deployment (the classification registry every model must join).

## Tests

`backend/tests/data_export/`.

Run them with `./scripts/dev.sh test --area data_export`.
