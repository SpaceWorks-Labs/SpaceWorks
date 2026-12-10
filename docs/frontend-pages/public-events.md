# Events calendar, event page and short link

## Route(s)

- `/events`
- `/m/:slug/events`
- `/events/:publicToken`
- `/m/:slug/events/:publicToken`
- `/e/:publicToken`

**Audience** Anonymous / eligible attendee. The tenant events surface depends on Events. The short-link route checks the token or code before resolving it. Registration and preview apply their own checks.

## What the page does

Browse events, open the schedule and registration options of a published event, or resolve an event code. Event pages can expose programme links, volunteers and public results where configured. Loading, missing-event and failed reads have separate states.

## What changed for 1.0.0 and why

- Event listings gained a linked public website with programme, speaker and venue information that organizers can publish. `5cb8c1992`, `0d7b19b79`
- Events can publish crew roles so visitors can find ways to help (#128 C-36). `17bd96939`
- The public event page can show the People’s Choice award alongside other results. `c852225fb`

## Backend it talks to

GET `/public/:slug/events/`, `/public/:slug/events/:publicToken/` and `/public/event-codes/:code/`. Keys include `['public-events', slug]`, `['public-event', slug, token]` and `['public-event-code', hostScope, code]`.

## Source

- [frontend/src/features/inventory/PublicEventsPage.tsx](../../frontend/src/features/inventory/PublicEventsPage.tsx)
- [frontend/src/features/inventory/PublicEventDetailPage.tsx](../../frontend/src/features/inventory/PublicEventDetailPage.tsx)
- [frontend/src/features/events/PublicEventCodePage.tsx](../../frontend/src/features/events/PublicEventCodePage.tsx)
