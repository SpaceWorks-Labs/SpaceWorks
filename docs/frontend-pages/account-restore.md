# Restore an archived account

## Route(s)

- `/account/restore`

**Audience** Former account holder. Direct route bypasses tenant loading. The server verifies the supplied recovery proof and account state.

## What the page does

Restore an eligible account through its available recovery method. Shows pending verification, failure and completion.

## What changed for 1.0.0 and why

- Account deletion gained an archive window and restore path so an eligible former account holder can return before purge. `d0cd31b9a`

## Backend it talks to

POST `/auth/account/restore/email` or `/phone` under the same prefix, and `/auth/account/restore/social/start` and `/complete`. Reads `/config` for available social providers.

## Source

- [frontend/src/features/auth/AccountRestorePage.tsx](../../frontend/src/features/auth/AccountRestorePage.tsx)
