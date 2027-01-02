# Event feedback

## Route(s)

- `/events/:publicToken/feedback`
- `/m/:slug/events/:publicToken/feedback`

**Audience** Visitor with event link. gate: see `PublicEventFeedbackPage.tsx`. The server supplies the form and decides whether a response is accepted.

## What the page does

Open the event feedback form and submit answers when it is available. Loading, form errors and the result of submission appear in the page.

## What changed for 1.0.0 and why

- Feedback supports anonymous and identified forms so organizers can choose the response policy (G36). `ec568275b`

## Backend it talks to

GET and POST `/public/:slug/events/:publicToken/feedback/`. Key `['public-event-feedback', makerspaceSlug, publicToken]`.

## Source

- [frontend/src/features/inventory/PublicEventFeedbackPage.tsx](../../frontend/src/features/inventory/PublicEventFeedbackPage.tsx)
