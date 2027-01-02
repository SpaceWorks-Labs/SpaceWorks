# Space security

## Route(s)

- `/admin/security`
- `/m/:slug/admin/security`
- `/admin/security/:section`
- `/m/:slug/admin/security/:section`

**Audience** Staff. `manage_makerspace` opens the tab. The server narrows settings to the Space Manager or superadmin, with step-up for sensitive writes. See the [console path rules](README.md#staff-console).

## What the page does

Review per-space sign-in policy and available key events. Change permitted settings after verification. The panel shows loading, validation, failure and refused actions.

## What changed for 1.0.0 and why

- Space security screens were updated in the staff condition and action pass. `b9b84646d`

## Backend it talks to

`/admin/makerspaces/:id/security-settings` and `/admin/makerspaces/:id/security/key-events`. Key `['security-key-events', id, page]`.

## Source

- [frontend/src/features/staff/SecuritySettingsPanel.tsx](../../frontend/src/features/staff/SecuritySettingsPanel.tsx)
