# boxes

## Owns

Handover boxes, the QR codes on boxes, containers and tools, and the immutable history of scans.

Entry points for other apps: `services_scans.record_scan`.

## Main models

`Box`, `QrCode`, `BoxScan`, `QrScanEvent`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/qr` | 6 | decided in the view, by space, record or role: see [api_views_external.py](api_views_external.py), [api_views_qr.py](api_views_qr.py) |
| `/api/v1/admin/qr/{pk}/print` | 1 | decided in the view, by space, record or role: see [api_views_qr.py](api_views_qr.py) |
| `/api/v1/admin/qr/{pk}/rebind-target` | 1 | decided in the view, by space, record or role: see [api_views_qr.py](api_views_qr.py) |
| `/api/v1/admin/qr/{pk}/revoke` | 1 | decided in the view, by space, record or role: see [api_views_qr.py](api_views_qr.py) |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A permission is named only when
every route in the row always asks for it; for the rest, the linked view decides. "Public" means no sign-in; such a
route may still need a signed link, a code or a key.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `scanner` (core), `qr_management` (core).
- Settings read: `EXTERNAL_UNIT_QR_REQUIRES_ASSET_UNITS`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `EXTERNAL_VALUE_MAX_LENGTH` (64).

## Calls

`accounts`, `admin_api`, `audit`, `core`, `encryption`, `hardware_requests`, `inventory`, `maintenance`,
`makerspaces`, `managed_hosting`, `tenant_rls`.

## Called by

`admin_api`, `card_designs`, `devices`, `events`, `hardware_requests`, `inventory`, `maintenance`, `makerspaces`,
`managed_hosting`, `operations`, `tenant_migration`.

## When its module is off

The app cannot be left out of a deployment (core inventory: box QR codes).

## Tests

No folder of its own yet; the shared suites under `backend/tests/` cover it.

Run them with `./scripts/dev.sh test --area lending`.
