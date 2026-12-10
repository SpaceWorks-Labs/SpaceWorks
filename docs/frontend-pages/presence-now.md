# Who is here now

## Route(s)

- `/now`
- `/m/:slug/now`

**Audience** Anonymous where published. Presence and public display settings govern what the endpoint publishes. Name visibility and opt-out are enforced by the server.

## What the page does

Read the currently published presence view. The screen can show an empty space and avoids public names according to the space’s privacy settings. Loading, unavailable and failed reads have separate feedback.

## What changed for 1.0.0 and why

- The public Here now display was added alongside check-in, renewal and privacy controls. `ccae10c86`
- Now sections follow the space’s configured display gates (FP2-D). `15b32e2c2`

## Backend it talks to

GET `/public/makerspaces/:slug/presence/now/` through `presenceApi.tv(slug)`. Key `presenceKeys.tv(slug)`.

## Source

- [frontend/src/features/presence/PresenceNowPage.tsx](../../frontend/src/features/presence/PresenceNowPage.tsx)
