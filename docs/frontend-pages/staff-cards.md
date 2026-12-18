# Member cards

## Route(s)

- `/admin/member-cards`
- `/m/:slug/admin/member-cards`

**Audience** Staff. `membership` plus a member, card scan/management, ID programme or card design approval action in `staffAccess.ts`. Limited grants can open the relevant subsection. See the [console path rules](README.md#staff-console).

## What the page does

Work with the cards, programmes or designs you can access. Eligible staff can preview sheets and track print jobs. The screen handles no cards, loading and preview or print errors.

## What changed for 1.0.0 and why

- The staff workspace gained member cards, ID programmes and event cards. `14680a179`
- Design previews, print jobs and desk actions gained practical editing and feedback so staff can prepare and verify a run (CP-FE2). `f1eb4a8dd`, `984d7ec94`

## Backend it talks to

Member-card APIs, card batch and sheet preview clients, and `/admin/card-jobs/:id/cancel` and `/result`. Keys include `['card-jobs', listPath]` and `['card-sheet-preview', previewPath, settings]`.

## Source

- [frontend/src/features/staff/panels/MemberCardsPanel.tsx](../../frontend/src/features/staff/panels/MemberCardsPanel.tsx)
- [frontend/src/features/staff/panels/LimitedPeoplePages.tsx](../../frontend/src/features/staff/panels/LimitedPeoplePages.tsx)
