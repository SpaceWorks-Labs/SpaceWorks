# Public card check

## Route(s)

- `/verify/c/:token`

**Audience** Anonymous / authorized staff. Public verification uses a card link token. The staff panel separately checks authorization on the server.

## What the page does

Check card validity. Public holder details follow consent. An authorized staff reader can see the separate staff panel and available actions. The page handles loading, invalid cards and failed reads.

## What changed for 1.0.0 and why

- A public card check was added as part of the member cards and ID programme rollout. `2f5dee520`
- Verification gained condition-specific feedback and a separate staff verification view (CP-FE2, FP2-F). `984d7ec94`, `78f0dc63a`

## Backend it talks to

GET `/public/card-verifications/:token` and, for the staff panel, `/admin/card-verifications/:token/staff`. Keys `['card-verify', token]` and `['card-verify-staff', token]`.

## Source

- [frontend/src/features/cards/CardVerifyPage.tsx](../../frontend/src/features/cards/CardVerifyPage.tsx)
