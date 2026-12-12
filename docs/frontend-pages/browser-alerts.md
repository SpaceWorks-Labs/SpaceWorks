# Browser notification setup

## Route(s)

- `/firebase-alerts/setup`

**Audience** Signed-in person opting in. Needs a recognized makerspace, a configured browser notifications project and browser permission.

## What the page does

Open the notification setup window, grant browser permission and report connection or setup failure. The form stays in the setup flow until it can confirm the device.

## What changed for 1.0.0 and why

- Browser notification opt-in gained a narrowly scoped worker so a reader can enable browser alerts from notification settings. `473643326`

## Backend it talks to

`/notifications/browser-firebase/:id/config`, `/challenge` and `/confirm`. Key `['firebase-browser-config', id]`.

## Source

- [frontend/src/features/notifications/firebase/FirebaseBridgePage.tsx](../../frontend/src/features/notifications/firebase/FirebaseBridgePage.tsx)
