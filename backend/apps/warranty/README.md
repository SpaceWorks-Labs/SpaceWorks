# warranty

## Owns

Warranty dates and documents for tracked assets and machines.

Entry points for other apps: `status.warranty_status`.

## Main models

`Warranty`, `WarrantyDocument`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/warranty/documents` | 2 | decided in the view, by space, record or role: see [views_documents.py](views_documents.py) |
| `/api/v1/admin/warranty/{pk}/documents` | 2 | decided in the view, by space, record or role: see [views_documents.py](views_documents.py) |
| `/api/v1/admin/assets/{pk}/warranty` | 1 | staff with `EDIT_INVENTORY` |
| `/api/v1/admin/machines/{pk}/warranty` | 1 | decided in the view, by space, record or role: see [views.py](views.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/warranties` | 1 | decided in the view, by space, record or role: see [views_report.py](views_report.py) |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A permission is named only when
every route in the row always asks for it; for the rest, the linked view decides. "Public" means no sign-in; such a
route may still need a signed link, a code or a key.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives `pre_delete` of `WarrantyDocument`, `post_delete` of `WarrantyDocument`.

## Settings, module and capability keys

- Module keys: none of its own.
- Capability keys: `machines.warranty`, `inventory.warranty`.
- Settings read: `BOUND_DOCUMENT_UPLOAD_KEYS`, `EVIDENCE_URL_TTL_SECONDS`, `STORAGE_CAPABILITIES_FILE`,
`WARRANTY_DOC_ALLOWED_MIME`, `WARRANTY_DOC_MAX_BYTES`; also the shared `AWS_` storage settings. Meanings are in the
[environment reference](../../../docs/environment-reference.md).

## Constants

Its limits: `WARRANTY_EXPIRY_SOON_DAYS` (30).

## Calls

`accounts`, `admin_api`, `audit`, `core`, `evidence`, `hardware_requests`, `inventory`, `machines`, `maker_formats`,
`makerspaces`, `procurement`, `separability`, `tenant_migration`.

## Called by

`machines`, `makerspaces`, `operations`, `tenant_migration`.

## When its module is off

A capability key that is off answers 404 with the code `feature_disabled` in the same way. A deployment can leave the
app out completely by naming `warranty` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while tables,
migrations and purge plans stay.

## Tests

`backend/tests/warranty/`.

Run them with `./scripts/dev.sh test --area inventory`.
