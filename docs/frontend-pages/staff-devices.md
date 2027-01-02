# Devices

## Route(s)

- `/admin/devices`
- `/m/:slug/admin/devices`

**Audience** Staff. `manage_devices` and `devices`. See the [console path rules](README.md#staff-console).

## What the page does

List enrolled devices, view details and create an enrollment or revoke a device. The screen shows loading, empty devices and failed device actions.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

GET `/admin/makerspace/:id/devices` and `/admin/devices/:id`. POST `/admin/devices/:id/enrollments` and `/revoke`. Keys `deviceQueryKeys.list` and `deviceQueryKeys.detail`.

## Source

- [frontend/src/features/staff/panels/DevicesPanel.tsx](../../frontend/src/features/staff/panels/DevicesPanel.tsx)
