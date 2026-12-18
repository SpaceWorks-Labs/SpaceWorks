# Event payouts

## Route(s)

- `/member/event-payouts`
- `/m/:slug/member/event-payouts`
- `/member/event-payouts/:obligationId`
- `/m/:slug/member/event-payouts/:obligationId`

**Audience** Signed-in payee. `ProgrammeAccess` checks the person session. Detail accepts a UUID-shaped obligation ID. Owner history works on a live host independently of the Events and reimbursement modules.

## What the page does

View your payouts and open the detail, including steps that are available for the payee. The screens show loading, an empty list and a refused or failed read.

## What changed for 1.0.0 and why

- Member payout history and detail gained direct links so a payee can follow a notice to the relevant obligation. `c55ff9060`

## Backend it talks to

GET `/member/event-payouts/` and payout detail and payee operations under it. Keys start with `memberPayoutKey(actorId)`.

## Source

- [frontend/src/features/events/eventAddons/MemberEventAddonRoutes.tsx](../../frontend/src/features/events/eventAddons/MemberEventAddonRoutes.tsx)
- [frontend/src/features/finance/eventPayouts/MemberPayoutHistory.tsx](../../frontend/src/features/finance/eventPayouts/MemberPayoutHistory.tsx)
- [frontend/src/features/finance/eventPayouts/MemberPayoutDetail.tsx](../../frontend/src/features/finance/eventPayouts/MemberPayoutDetail.tsx)
