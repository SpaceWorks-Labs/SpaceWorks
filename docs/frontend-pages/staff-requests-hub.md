# Requests

## Route(s)

- `/admin/decisions`
- `/m/:slug/admin/decisions`
- `/guest-admin/decisions`

**Audience** Staff. Superadmin or any action in `HUB_ACTIONS`. The server narrows the request types by action. See the [console path rules](README.md#staff-console).

## What the page does

Find pending decisions for the areas you can act on. Filter by request type, status, assignee or date. Supported types offer a row action. Other rows link to the source queue. A failed read has its own state alongside loading and empty results.

## What changed for 1.0.0 and why

- The hub shows explicit failures and empty results so staff can distinguish work that could not load from a queue with nothing to decide. `3312074ff`, `9d4a264aa`

## Backend it talks to

`/admin/makerspace/:id/requests-hub` and its count query. Keys `requestsHubKeys.list` and `requestsHubKeys.total`.

## Source

- [frontend/src/features/requestsHub/RequestsHub.tsx](../../frontend/src/features/requestsHub/RequestsHub.tsx)
- [frontend/src/features/staff/staffAccess.ts](../../frontend/src/features/staff/staffAccess.ts)
