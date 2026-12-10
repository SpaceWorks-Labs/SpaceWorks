# Containers and QR tools

## Route(s)

- `/admin/containers`
- `/m/:slug/admin/containers`
- `/admin/qr-tools`
- `/m/:slug/admin/qr-tools`

**Audience** Staff. `manage_qr` and `loans.enabled`. Containers requires `containers`. QR tools requires `qr_print_batches`. See the [console path rules](README.md#staff-console).

## What the page does

Manage containers, inspect contents and move or label stock when authorized. QR tools creates and manages printable label batches. Empty batches, loading, invalid input and failed print commands have visible states.

## What changed for 1.0.0 and why

- QR handling was hardened with the lending screens so failed operations are visible at the desk. `3312074ff`

## Backend it talks to

`/admin/qr/boxes`, `/admin/containers/:id/move`, `/admin/assets/:id/qr` and `/admin/qr-print-batches/:id/label-commands`. Printer query `['devices', makerspaceId, 'label-printers']`.

## Source

- [frontend/src/features/staff/panels/ContainersPanel.tsx](../../frontend/src/features/staff/panels/ContainersPanel.tsx)
- [frontend/src/features/staff/panels/QrTools.tsx](../../frontend/src/features/staff/panels/QrTools.tsx)
