# My events, event history and ticket

## Route(s)

- `/member/events`
- `/m/:slug/member/events`
- `/member/events/history`
- `/m/:slug/member/events/history`
- `/member/events/:registrationId/ticket`
- `/m/:slug/member/events/:registrationId/ticket`

**Audience** Signed-in attendee. The Events tab requires `membership` and `events` with active membership for activity. History and the ticket page use separate owner access checks.

## What the page does

See event activity, revisit previous registrations and open your ticket. The ticket shows its event details and QR when available. Signed-out, empty and unavailable states are distinct. A tenantless ticket link on the central portal tells the attendee where to find the ticket.

## What changed for 1.0.0 and why

- Dedicated event history workflows were completed so attendees can revisit past registrations. `6773f90cf`
- Event member surfaces handle module-off refusal explicitly so disabled routes do not look like an empty history (FE-1). `330597803`

## Backend it talks to

GET `/member/makerspaces/:id/event-history/`, `/member/makerspaces/:id/activity` and `/member/makerspaces/:id/event-registrations/:registrationId/ticket/`. Ticket and calendar downloads use `ticket.png` and `calendar.ics` under the registration path. Ticket key `['event-ticket', makerspaceId, actorId, registrationId]`.

## Source

- [frontend/src/features/members/MemberArea.tsx](../../frontend/src/features/members/MemberArea.tsx)
- [frontend/src/features/events/MemberEventHistoryPage.tsx](../../frontend/src/features/events/MemberEventHistoryPage.tsx)
- [frontend/src/features/events/MemberEventTicketPage.tsx](../../frontend/src/features/events/MemberEventTicketPage.tsx)
