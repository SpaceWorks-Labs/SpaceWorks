# Account and account portal

## Route(s)

- `/member/account`
- `/m/:slug/member/account`
- `/member/account-portal`
- `/m/:slug/member/account-portal`

**Audience** Signed-in person. Account utilities use the person session. Individual membership and messaging sections apply their own checks.

## What the page does

Manage account and sign-in options, language and notification preferences, and open security or personal data tools. The portal shows sign-in, pending and error states when account information is unavailable.

## What changed for 1.0.0 and why

- Personal API tokens and connected apps are linked from the account menus so users can manage their own access (#196). `e4002bed4`
- Account settings gained a language switcher so users can select their interface language. `a5c2c116b`

## Backend it talks to

GET `/auth/me` and account, passkey, membership and notification APIs through the account panels. The portal’s account read uses `['member', 'profile']`.

## Source

- [frontend/src/features/members/MemberAccountPage.tsx](../../frontend/src/features/members/MemberAccountPage.tsx)
- [frontend/src/features/members/MemberArea.tsx](../../frontend/src/features/members/MemberArea.tsx)
- [frontend/src/features/members/MemberPortalTabs.tsx](../../frontend/src/features/members/MemberPortalTabs.tsx)
