# Report an unrecognized sign-in

## Route(s)

- `/security/not-me`

**Audience** Security alert recipient. The backend checks the security alert proof. The route itself opens from the link.

## What the page does

Confirm that a sign-in was unfamiliar. The screen shows pending, failure and the result of reporting it.

## What changed for 1.0.0 and why

- The alert gained a response page so a recipient can report an unfamiliar sign-in (S-D). `1a066f5fb`

## Backend it talks to

POST `/auth/security-alerts/not-me`.

## Source

- [frontend/src/features/auth/NotMePage.tsx](../../frontend/src/features/auth/NotMePage.tsx)
