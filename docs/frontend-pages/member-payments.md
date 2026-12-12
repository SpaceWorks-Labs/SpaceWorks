# My payments and archived balances

## Route(s)

- `/member/payments`
- `/m/:slug/member/payments`
- `/member/archived`

**Audience** Signed-in charge owner. Payments use owner access, including eligible restricted users. Archived payments bypass tenant bootstrap and use the owner session.

## What the page does

See amounts owed, receipts, refunds and eligible payment actions. Archived balances have their own recovery page. The pages show loading, empty and error states and ask for sign-in when needed.

## What changed for 1.0.0 and why

- Restricted members can still pay their own charges so a restriction does not prevent settlement. `0d656825e`
- Online Pay now follows the rail and amounts can be absent where appropriate so the page reflects what the owner can actually do (FE-1, FP2-B). `330597803`, `05fe8a131`

## Backend it talks to

GET `/member/makerspaces/:id/payments` and `/member/archived-payments`. Keys `['member', resolvedSlug, 'payments']` and `['member', 'archived-payments']`.

## Source

- [frontend/src/features/members/MemberArea.tsx](../../frontend/src/features/members/MemberArea.tsx)
- [frontend/src/features/members/ArchivedPayments.tsx](../../frontend/src/features/members/ArchivedPayments.tsx)
