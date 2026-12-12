# Borrow requests

## Route(s)

- `/admin/requests`
- `/m/:slug/admin/requests`
- `/guest-admin/requests`

**Audience** Staff. Any of `accept_request`, `reject_request`, `assign_box`, `issue_request`, `issue_direct_loan` or `return_request`, with `loans.enabled`. See the [console path rules](README.md#staff-console).

## What the page does

Search and work through the borrowing queue. Available actions include review, box assignment, issue and return according to authority and state. The issue and return steps collect evidence. Loading, empty, failed and refused actions have separate feedback.

## What changed for 1.0.0 and why

- The borrow queue and handover steps use the new front-desk layout. `3d4117737`
- The queue shares the evidence and QR state fixes so staff can tell which step failed. `3312074ff`
- Returned rows drop the stale due line so completed loans do not look overdue. `7cbe4b0ab`

## Backend it talks to

Staff and guest-admin request reads, including POST `/admin/requests/:id/accept`, `/reject`, `/assign-box`, `/issue` and `/return` under the request path, plus evidence upload, and kiosk replay recovery under `/admin/makerspace/:id/kiosk-replays/`.

## Source

- [frontend/src/features/staff/panels/RequestsPanel.tsx](../../frontend/src/features/staff/panels/RequestsPanel.tsx)
