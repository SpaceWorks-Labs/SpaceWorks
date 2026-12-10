# Event orders, ticket claims and series passes

## Route(s)

- `/member/orders`
- `/member/orders/:orderId`
- `/m/:slug/member/orders`
- `/m/:slug/member/orders/:orderId`
- `/member/ticket-claims/:token`
- `/member/ticket-transfers/:token`
- `/m/:slug/member/ticket-claims/:token`
- `/m/:slug/member/ticket-transfers/:token`
- `/member/series/:seriesId/passes`
- `/m/:slug/member/series/:seriesId/passes`

**Audience** Signed-in buyer / invited attendee. Order and pass actions require the member’s session and event scope. Claim and transfer use the supplied link token and recipient checks.

## What the page does

Review ticket orders, claim or accept a transferred ticket, and view or buy a series pass when offered. The pages distinguish loading, empty order lists, invalid invitation links and failed actions.

## What changed for 1.0.0 and why

- Ticket orders and a claim page were added so members can find purchased tickets and recipients can claim theirs. `4acbe6de9`
- Members gained series passes and ticket transfers (L6). `bbfbacc4e`
- Free events retain ticket flows with hidden prices so members can claim tickets while charges are off (#184). `63a320548`

## Backend it talks to

GET `/member/makerspaces/:id/orders/` and order detail, and GET or POST `/member/ticket-claims/:token/` or `/member/ticket-transfers/:token/`. Series pass reads use the event series client. Keys `ticketingKeys.orders`, `ticketingKeys.claim` and `['member-series-passes', makerspaceId, id]`.

## Source

- [frontend/src/features/events/ticketing/MemberOrdersPage.tsx](../../frontend/src/features/events/ticketing/MemberOrdersPage.tsx)
- [frontend/src/features/events/ticketing/TicketClaimPage.tsx](../../frontend/src/features/events/ticketing/TicketClaimPage.tsx)
- [frontend/src/features/events/ticketing/MemberSeriesPassPage.tsx](../../frontend/src/features/events/ticketing/MemberSeriesPassPage.tsx)
- [frontend/src/features/events/ticketing/ticketingApi.ts](../../frontend/src/features/events/ticketing/ticketingApi.ts)
