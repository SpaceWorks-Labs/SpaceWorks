# Confirm a new e-mail address

## Route(s)

- `/security/email`

**Audience** A signed-in person who asked to change their e-mail address. The route opens from the link sent to the new address.

## What the page does

It reads the link once, removes it from the address bar and waits for the person to press "Use this address". A signed-out person is asked to sign in and open the link again. After the change every session has ended, so the page offers sign-in.

## What changed for 1.0.0 and why

- New page: a person can change the e-mail address of their own account (decision 2263d).

## Backend it talks to

POST `/auth/email-change/confirm`. The form that asks for the link is on `/mfa` and posts `/auth/email-change`.

## Source

- [frontend/src/features/auth/ConfirmEmailPage.tsx](../../frontend/src/features/auth/ConfirmEmailPage.tsx)
