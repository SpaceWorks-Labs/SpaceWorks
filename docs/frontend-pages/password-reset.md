# Password recovery

## Route(s)

- `/reset-password`
- `/admin/reset-password`
- `/m/:slug/admin/reset-password`

**Audience** Anonymous / recipient with reset proof. The selected route and proof determine the recovery flow. Console recovery uses the person account for a space console.

## What the page does

Ask for a reset code or follow a valid recovery link, choose a new password and see completion or the reason a step failed.

## What changed for 1.0.0 and why

- The space console resets the person’s password so staff can recover the same account they use across the site (U-A2). `1596051ba`

## Backend it talks to

POST `/auth/forgot-password` and `/auth/reset-password`.

## Source

- [frontend/src/features/staff/ResetPasswordPage.tsx](../../frontend/src/features/staff/ResetPasswordPage.tsx)
- [frontend/src/features/auth/ConsolePasswordResetPage.tsx](../../frontend/src/features/auth/ConsolePasswordResetPage.tsx)
- [frontend/src/features/auth/passwordRecovery.ts](../../frontend/src/features/auth/passwordRecovery.ts)
