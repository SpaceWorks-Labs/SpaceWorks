# Unsubscribe from notifications

## Route(s)

- `/unsubscribe/:token`

**Audience** Notification recipient. Uses the token from the notification link. The server determines whether it is valid.

## What the page does

Confirm unsubscribe and see whether it completed. Pending and failed requests have separate feedback.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

POST `/notifications/unsubscribe/:token`.

## Source

- [frontend/src/features/notifications/UnsubscribePage.tsx](../../frontend/src/features/notifications/UnsubscribePage.tsx)
