# Pay a charge from a link

## Route(s)

- `/pay/:token`

**Audience** Payer with link. The server accepts the payment token and returns allowed actions for the charge.

## What the page does

View the charge and its status. If eligible, start payment or submit the available offline claim. The page shows loading, invalid or unavailable links and action errors. The checkout return at `/pay/complete` shows acknowledgement or cancellation.

## What changed for 1.0.0 and why

- The page hides Pay now when the online rail is unavailable so the payer sees only usable actions (FE-1). `330597803`

## Backend it talks to

GET `/public/pay/:token`. POST `/public/pay/:token/checkout` and the offline claim operation through `payLinkRequest`. Key `['pay-link', token]`.

## Source

- [frontend/src/features/finance/PayLinkPage.tsx](../../frontend/src/features/finance/PayLinkPage.tsx)
- [frontend/src/features/finance/financeApi.ts](../../frontend/src/features/finance/financeApi.ts)
