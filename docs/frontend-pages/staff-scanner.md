# Console scanner

## Route(s)

- `/admin/scanner`
- `/m/:slug/admin/scanner`

**Audience** Staff. `manage_qr` or `view_inventory`, with `loans.enabled` and `scanner`. QR management changes require `manage_qr`. Handover-only actors use the scan steps in their own queue. See the [console path rules](README.md#staff-console).

## What the page does

Resolve a scanned or typed label and inspect its target. Eligible staff can register, rebind or revoke labels. Shows pending, invalid and refused resolution or write states.

## What changed for 1.0.0 and why

- The scanner gained real resolution and refusal states so staff can tell what happened to a lookup. `3312074ff`, `9d4a264aa`

## Backend it talks to

POST `/admin/qr/resolve`, `/admin/qr/external`, `/admin/qr/:id/rebind-target` and `/admin/qr/:id/revoke`.

## Source

- [frontend/src/features/staff/panels/ScannerPanel.tsx](../../frontend/src/features/staff/panels/ScannerPanel.tsx)
