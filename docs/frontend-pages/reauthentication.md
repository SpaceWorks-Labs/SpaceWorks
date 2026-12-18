# Recent verification return

## Route(s)

- `/reauth/callback`
- `/reauth/confirm`

**Audience** Signed-in person / platform account in a verification flow. Needs a pending verification flow and a valid response. `ReauthenticationReturn` selects callback or confirmation by path.

## What the page does

Shows the result of a verification step and returns it to the action that asked for proof. Invalid or unsuccessful responses get a failure state.

## What changed for 1.0.0 and why

- Recent reauthentication was added for sensitive changes so an existing sign-in alone does not authorize them. `12a375b5d`

## Backend it talks to

The parent dialog uses `/auth/reauth`, enrollment email, passkey or social verification endpoints. The return page completes the browser handoff.

## Source

- [frontend/src/features/auth/ReauthenticationReturn.tsx](../../frontend/src/features/auth/ReauthenticationReturn.tsx)
- [frontend/src/features/auth/ReauthenticationDialog.tsx](../../frontend/src/features/auth/ReauthenticationDialog.tsx)
