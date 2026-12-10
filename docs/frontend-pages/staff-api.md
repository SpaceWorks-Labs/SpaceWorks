# Space API access

## Route(s)

- `/admin/api-access`
- `/m/:slug/admin/api-access`

**Audience** Staff. The tab is reachable in an eligible staff workspace. Space managers and superadmins manage clients. Other staff use the request branch. Server checks and recent reauthentication apply to sensitive changes. See the [console path rules](README.md#staff-console).

## What the page does

Request API access or manage eligible space clients and OAuth applications. The panel shows loading, empty records and validation or refused mutations.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

`/admin/api-key-requests`, `/admin/makerspace/:id/api-clients`, `/admin/api-clients/:id` with `rotate-secret`, and space OAuth apps under `/admin/makerspace/:id/oauth-apps`.

## Source

- [frontend/src/features/staff/ApiClientsPanel.tsx](../../frontend/src/features/staff/ApiClientsPanel.tsx)
