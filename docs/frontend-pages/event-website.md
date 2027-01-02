# Published event schedule, session and speaker

## Route(s)

- `/events/:publicToken/schedule`
- `/events/:publicToken/sessions/:sessionSlug`
- `/events/:publicToken/speakers/:speakerSlug`
- `/m/:slug/events/:publicToken/schedule`
- `/m/:slug/events/:publicToken/sessions/:sessionSlug`
- `/m/:slug/events/:publicToken/speakers/:speakerSlug`

**Audience** Anonymous. The event website and the requested public entry must be available. Preview follows the event website’s authorization checks.

## What the page does

Read an event’s schedule and open a session or speaker by its slug. A missing event or missing entry shows an unavailable view. Request failures have their own state.

## What changed for 1.0.0 and why

- The event website gained composed public sections and draft/release editing so published event information can be maintained separately from the draft. `0d7b19b79`

## Backend it talks to

GET `/public/:slug/events/:publicToken/website/` and the event detail endpoint. Keys are `['public-event-website', slug, token]` and `['public-event', slug, token]`.

## Source

- [frontend/src/features/events/PublicWebsiteDetailPage.tsx](../../frontend/src/features/events/PublicWebsiteDetailPage.tsx)
