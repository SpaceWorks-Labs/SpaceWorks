# Project gallery and results

## Route(s)

- `/events/:publicToken/gallery`
- `/events/:publicToken/gallery/:entryPublicId`
- `/events/:publicToken/results`
- `/m/:slug/events/:publicToken/gallery`
- `/m/:slug/events/:publicToken/gallery/:entryPublicId`
- `/m/:slug/events/:publicToken/results`

**Audience** Anonymous / eligible voter. Public reads require published event content. Voting needs `events.peoples_choice`, a signed-in person and the event’s ballot rules.

## What the page does

Browse published entries, open an individual project and view published results. The gallery can show filters and People’s Choice where available. Empty and unavailable views are distinct from a failed read.

## What changed for 1.0.0 and why

- Public gallery choice fields became filters so visitors can narrow projects (S7, #180). `886483211`
- Gallery voting and the results award were added for People’s Choice. `c852225fb`

## Backend it talks to

GET `/public/event-programmes/:token/gallery/` and `/public/event-programmes/:token/peoples-choice/`. Ballots use `/member/makerspaces/:id/events/:eventId/peoples-choice/`. Key prefix `public-project-gallery`.

## Source

- [frontend/src/features/events/programme/PublicProgrammePage.tsx](../../frontend/src/features/events/programme/PublicProgrammePage.tsx)
