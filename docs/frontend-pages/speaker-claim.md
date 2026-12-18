# Claim a speaker profile

## Route(s)

- `/member/speaker-claim`
- `/m/:slug/member/speaker-claim`

**Audience** Invited signed-in speaker. The account must be signed in and the claim token must be accepted by the server.

## What the page does

Open the invitation, sign in and confirm the claim. The page shows missing token, failure and completion feedback.

## What changed for 1.0.0 and why

- Events gained account-linked speakers so an invited speaker can claim the association with their own account. `8cbb84d91`

## Backend it talks to

GET `/auth/me`. POST `/member/event-speaker-claims/`.

## Source

- [frontend/src/features/events/SpeakerClaimPage.tsx](../../frontend/src/features/events/SpeakerClaimPage.tsx)
