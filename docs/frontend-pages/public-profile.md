# Public profile and account profile lookup

## Route(s)

- `/:handle`
- `/profiles/by-account/:accountId`

**Audience** Anonymous / signed-in account. The handle route is public. By-account lookup uses the person session and the server decides what the viewer can see.

## What the page does

A handle can resolve to a published page or a public account card. The account lookup gives an authorized viewer the account’s visible profile. Profile sections may include memberships, projects or activity when published. Missing pages and failed loads have separate views.

## What changed for 1.0.0 and why

- The public handle card gained active memberships, roles and since dates under CX13. `db8a31b02`
- Profile and photo screens gained explicit condition states as part of the display and profile pass (G6). `9582c8f0b`

## Backend it talks to

GET `/public/page-handles/:handle/`, `/public/profiles/:handle/` and `/profiles/by-account/:accountId/`. Profile section queries use `['public-profile', handle, …]`.

## Source

- [frontend/src/features/publicPages/PublicHandlePage.tsx](../../frontend/src/features/publicPages/PublicHandlePage.tsx)
- [frontend/src/features/profile/ProfileByAccountPage.tsx](../../frontend/src/features/profile/ProfileByAccountPage.tsx)
