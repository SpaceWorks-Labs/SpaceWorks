# Two-step sign-in settings

## Route(s)

- `/mfa`

**Audience** Signed-in person / platform account. Session context must be restored. Server rules apply to factor changes and disabling. Staff admission still applies its own requirements.

## What the page does

Set up or manage two-step sign-in, recovery codes and eligible passkeys. See current state and pending or failed factor actions. Protected changes may ask for verification.

## What changed for 1.0.0 and why

- Add a passkey in place during enrolment so users can complete the required setup without leaving the screen. `f6d8a5363`

## Backend it talks to

`/auth/mfa`, `/auth/mfa/recovery`, `/auth/mfa/disable`, plus `/auth/passkeys` and `/auth/reauth`. The status query adds `mfa-status` to the reauthentication session key.

## Source

- [frontend/src/features/auth/MfaAccountPage.tsx](../../frontend/src/features/auth/MfaAccountPage.tsx)
