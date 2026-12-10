# Loans and borrowing history

## Route(s)

- `/member/loans`
- `/m/:slug/member/loans`
- `/member/loans/history`
- `/m/:slug/member/loans/history`

**Audience** Signed-in member / borrower. The tab requires `membership`, `request_workflow` and `loans.enabled`. Its activity panel needs an active membership. The history route separately checks borrower ownership.

## What the page does

See loan activity, due and pickup information and eligible request actions. The history page keeps the borrower’s past requests together. Loading, empty or unavailable history and sign-in are shown separately.

## What changed for 1.0.0 and why

- Withdrawal and pickup windows were added so borrowers can release a request they no longer need and know the collection deadline (L12b). `9e642a266`
- Dedicated history workflows were completed so members can revisit past activity. `6773f90cf`

## Backend it talks to

GET `/member/makerspaces/:id/activity` and `/member/makerspaces/:id/borrowing-history?period=:period&page=:page`. Keys `['member', resolvedSlug, 'activity']` and `['member', 'borrowing-history', makerspaceId, actorId, period, page]`.

## Source

- [frontend/src/features/members/MemberArea.tsx](../../frontend/src/features/members/MemberArea.tsx)
- [frontend/src/features/members/MemberPortalTabs.tsx](../../frontend/src/features/members/MemberPortalTabs.tsx)
- [frontend/src/features/members/MemberBorrowingHistoryPage.tsx](../../frontend/src/features/members/MemberBorrowingHistoryPage.tsx)
- [frontend/src/features/members/borrowingHistoryApi.ts](../../frontend/src/features/members/borrowingHistoryApi.ts)
