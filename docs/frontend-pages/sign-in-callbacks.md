# Hosted sign-in and native GitHub return

## Route(s)

- `/auth/supabase/callback`
- `/app/auth/github/callback`

**Audience** Visitor returning from provider. The hosted callback checks its saved state. The native callback expects the GitHub response intended for the app.

## What the page does

The hosted page finishes a provider sign-in or account link and reports failure. The native callback hands the browser response back to the app and provides a recovery link if needed.

## What changed for 1.0.0 and why

- GitHub sign-in was added to the supported sign-in methods. `e7c2803a4`

## Backend it talks to

Hosted exchange and linking use `/auth/social/hosted/:provider/exchange` and `/link`. The native GitHub browser return is an app handoff.

## Source

- [frontend/src/features/auth/HostedIdpCallbackPage.tsx](../../frontend/src/features/auth/HostedIdpCallbackPage.tsx)
- [frontend/src/features/auth/GithubAppCallbackPage.tsx](../../frontend/src/features/auth/GithubAppCallbackPage.tsx)
- [frontend/src/features/auth/hostedIdp.ts](../../frontend/src/features/auth/hostedIdp.ts)
