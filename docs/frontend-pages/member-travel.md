# Travel support and reimbursement forms

## Route(s)

- `/member/events/:eventId/reimbursement`
- `/m/:slug/member/events/:eventId/reimbursement`
- `/member/events/:eventId/reimbursement/:view`
- `/m/:slug/member/events/:eventId/reimbursement/:view`

**Audience** Signed-in event participant. The route selector accepts `request`, `claim` and `appeal` as views. It checks `event_reimbursements`, a valid space and numeric event ID before `ProgrammeAccess`.

## What the page does

View the travel support decision and open a request, claim or appeal when offered. The screens show pending work, submission errors and an unavailable view when the route’s space or module cannot be used.

## What changed for 1.0.0 and why

- Travel support screens gained direct routes so an eligible person can open a request or claim from a link. `c55ff9060`

## Backend it talks to

GET `/member/makerspaces/:id/events/:eventId/reimbursement/`. Commands for the request, claim or appeal use the private reimbursement client and invalidate `reimbursementKey(scope)`.

## Source

- [frontend/src/features/events/eventAddons/MemberEventAddonRoutes.tsx](../../frontend/src/features/events/eventAddons/MemberEventAddonRoutes.tsx)
- [frontend/src/features/events/reimbursements/Reimbursements.tsx](../../frontend/src/features/events/reimbursements/Reimbursements.tsx)
- [frontend/src/features/events/reimbursements/api.ts](../../frontend/src/features/events/reimbursements/api.ts)
