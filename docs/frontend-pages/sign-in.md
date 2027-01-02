# Person sign-in and onboarding

## Route(s)

- `/member`
- `/member/account`
- `/admin/*`
- `/guest-admin/*`

**Audience** Anonymous / person account. These are entry points to embedded forms. Available sign-in methods come from configuration and the account. Staff access adds the separate console admission and second-factor checks.

## What the page does

Sign in or create an account where offered, continue through verification and choose a username when required. Shows pending, field errors and prompts for the next step.

## What changed for 1.0.0 and why

- Person sign-in added passkeys and CAPTCHA for the configured admission flow (S-D). `f27160f6d`
- Unsupported passkey autofill stays silent so the regular sign-in form can continue. `0c7dc1935`
- Sign-in stays complete while session restoration and account loading finish. `e6664421d`

## Backend it talks to

`/config`, `/auth/login`, `/auth/member-sign-up`, `/auth/email-verification/confirm` and passkey or MFA challenge routes. Handle availability uses `/handles/check`.

## Source

- [frontend/src/features/members/MemberArea.tsx](../../frontend/src/features/members/MemberArea.tsx)
- [frontend/src/features/staff/StaffApp.tsx](../../frontend/src/features/staff/StaffApp.tsx)
- [frontend/src/features/profile/username/ChooseUsernameGate.tsx](../../frontend/src/features/profile/username/ChooseUsernameGate.tsx)
