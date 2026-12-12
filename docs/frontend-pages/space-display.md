# Paired space display

## Route(s)

- `/display`

**Audience** Unpaired or paired screen / staff pairs it. The screen registers first. Staff claim its pairing code in space settings. Paired reads use the screen token.

## What the page does

Show a pairing code on a new screen and show configured space sections after pairing. Waiting, revoked or unavailable display state and loss of server contact have visible feedback.

## What changed for 1.0.0 and why

- Display sections follow the space’s display configuration so screens only show enabled content (FP2-D). `15b32e2c2`
- The screen reports lost server contact even when the browser is offline so viewers can tell the data stopped updating. `1ae0ca82e`

## Backend it talks to

POST `/space-displays/register/`. GET `/space-displays/state/`. The state uses `displayStateKey(token)`.

## Source

- [frontend/src/features/spaceDisplay/SpaceDisplayPage.tsx](../../frontend/src/features/spaceDisplay/SpaceDisplayPage.tsx)
