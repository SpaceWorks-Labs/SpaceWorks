# devices

## Owns

Enrolled hardware: printers, label printers, shelf lights, access readers and kiosks. Enrollment, signed requests,
commands and their leases, adapter media and webhooks, and offline detection.

Entry points for other apps: `route_registry.entry_for`.

## Main models

`Device`, `AdapterBinding`, `DeviceCommand`, `LabelPrintCommand`, `PrinterJob`, `AdapterAccessCache`,
`AdapterAccessLog`, `AdapterArtifact`, `AdapterCommand`, `AdapterConfigVersion`, `AdapterCredential`, `AdapterEvent`.
The app has 31 models in all; these are the ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/device/adapter` | 16 | a device's key |
| `/api/v1/device/adapter/v1/kiosk/sessions` | 5 | a device's key |
| `/api/v1/admin/makerspace/{makerspace_id}/shelf-pointer` | 4 | decided in the view, by space, record or role: see [views_shelf.py](views_shelf.py) |
| `/api/v1/device/adapter/v1/jobs` | 4 | a device's key |
| `/api/v1/admin/adapters/{pk}/webhook` | 3 | decided in the view, by space, record or role: see [views_adapter_push.py](views_adapter_push.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/machine-types` | 3 | staff with `MANAGE_DEVICES` |
| `/api/v1/device/adapter/v1/media` | 3 | a device's key |
| `/api/v1/admin/adapter-artifacts/{pk}/url` | 1 | decided in the view, by space, record or role: see [views_adapter_media_staff.py](views_adapter_media_staff.py) |
| `/api/v1/admin/adapter-bindings/{pk}` | 1 | staff with `MANAGE_DEVICES` |
| `/api/v1/admin/adapter-bindings/{pk}/aim` | 1 | staff with `MANAGE_DEVICES` |
| `/api/v1/admin/adapter-bindings/{pk}/artifacts` | 1 | decided in the view, by space, record or role: see [views_adapter_media_staff.py](views_adapter_media_staff.py) |
| `/api/v1/admin/adapter-bindings/{pk}/commands` | 1 | decided in the view, by space, record or role: see [views_adapter_admin.py](views_adapter_admin.py) |

57 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `adapter_media_sweep_task` | every 10 minutes |
| `adapter_safety_sweep_task` | every minute |
| `adapter_webhook_sweep_task` | every minute |
| `purge_adapter_recordings_task` | daily at 03:40 UTC |
| `scan_offline_devices_task` | every minute |

Started on demand by the app: `deliver_adapter_webhook_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `devices`.
- Capability keys: `machines.integrations`, `machines.integrations.access`, `machines.integrations.usage_billing`,
`machines.integrations.video`, `machines.integrations.kiosk`, `machines.integrations.recording`,
`machines.integrations.audio`, `machines.integrations.talk`, `machines.integrations.audio_recording`,
`machines.integrations.artifacts`, `machines.integrations.detections`, `machines.integrations.telemetry_history`,
`machines.integrations.diagnostics`, `machines.integrations.offline_cache`.
- Settings read: `ADAPTER_ACCESS_CACHE_TTL_SECONDS`, `ADAPTER_ARTIFACT_RETENTION_DAYS`,
`ADAPTER_CACHE_KEY_GRACE_DAYS`, `ADAPTER_CACHE_KEY_ROTATED_AT`, `ADAPTER_CACHE_KEY_VERSION`,
`ADAPTER_OFFLINE_MAX_AGE_SECONDS`, `ADAPTER_TURN_SECRET`, `ADAPTER_TURN_URLS`, `DEVICE_COMMAND_LEASE_SECONDS`,
`DEVICE_COMMAND_MAX_ATTEMPTS`, `DEVICE_ENROLLMENT_TTL_SECONDS`, `DEVICE_NONCE_TTL_SECONDS`,
`DEVICE_SIGNATURE_MAX_SKEW_SECONDS`, `EVIDENCE_ALLOWED_MIME`, `EVIDENCE_MAX_BYTES`, `EVIDENCE_URL_TTL_SECONDS` and 2
more; also the shared `AWS_` storage settings. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `DEFAULT_LASER_MAX_ON_SECONDS` (60), `DEFAULT_MAX_AGE` (604,800), `DEFAULT_TTL` (900),
`MAX_ATTEMPTS` (6), `MAX_BYTES` (16,384), `MAX_COOLDOWN` (86,400), `MAX_COVERAGE_TARGETS` (200), `MAX_ENTRIES`
(5,000), `MAX_ERRORS` (10), `MAX_FAILED_ATTEMPTS` (5).

## Calls

`accounts`, `admin_api`, `audit`, `boxes`, `core`, `encryption`, `evidence`, `hardware_requests`, `integrations`,
`inventory`, `machines`, `maker_formats`, `makerspaces`, `managed_hosting`, `operations`, `presence`, `separability`,
`storage_capabilities`, `tenant_migration`.

## Called by

`backup`, `machines`, `makerspaces`, `managed_hosting`, `operations`, `tenant_migration`.

## When its module is off

With `devices` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. A capability key that is off answers
404 with the code `feature_disabled` in the same way. A deployment can leave the app out completely by naming
`devices` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while tables, migrations and purge plans
stay.

## Tests

`backend/tests/devices/`.

Run them with `./scripts/dev.sh test --area devices`.
