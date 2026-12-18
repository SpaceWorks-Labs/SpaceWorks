# My cards and card invitation

## Route(s)

- `/member/cards`
- `/member/cards/accept`
- `/m/:slug/member/cards`
- `/m/:slug/member/cards/accept`

**Audience** Signed-in person / invited recipient. The wallet restores the person session. The acceptance page needs the card invitation and server approval.

## What the page does

View cards and available images or wallet passes, review permitted card settings and accept an invitation. Empty wallet, loading, missing link and permission errors have separate feedback.

## What changed for 1.0.0 and why

- My cards was added so holders can reach their cards independently of the staff desk. `2f5dee520`
- Wallet and credential screens gained condition-specific feedback for card holders (CP-FE2). `984d7ec94`

## Backend it talks to

GET `/member/cards` and card image, preference, pass and invitation operations via the wallet client. Keys include `myCardsKey` and `['member', 'card-image', kind, id, side]`.

## Source

- [frontend/src/features/members/wallet/WalletPage.tsx](../../frontend/src/features/members/wallet/WalletPage.tsx)
- [frontend/src/features/members/wallet/InviteAcceptPage.tsx](../../frontend/src/features/members/wallet/InviteAcceptPage.tsx)
- [frontend/src/features/cards/CardRoutes.tsx](../../frontend/src/features/cards/CardRoutes.tsx)
