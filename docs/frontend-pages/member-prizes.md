# My prizes

## Route(s)

- `/member/prizes`
- `/m/:slug/member/prizes`

**Audience** Signed-in person. `MemberEventAddonRoutes` requires a resolved space and passes the person through `ProgrammeAccess`.

## What the page does

See awards and any split or claim available to you. The page distinguishes loading, no prizes and request errors.

## What changed for 1.0.0 and why

- My prizes was added so winners can see awards, splits and claims. `3d0fe2eb8`

## Backend it talks to

GET `/member/makerspaces/:id/prizes/` and event-scoped prize operations. Keys include `['member-prizes-team', actorId, makerspaceId, eventId]` for team prize data.

## Source

- [frontend/src/features/events/eventAddons/MemberEventAddonRoutes.tsx](../../frontend/src/features/events/eventAddons/MemberEventAddonRoutes.tsx)
- [frontend/src/features/events/prizes/MyPrizes.tsx](../../frontend/src/features/events/prizes/MyPrizes.tsx)
