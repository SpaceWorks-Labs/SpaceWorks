# roadmap

## Owns

Nothing at runtime. The `RoadmapItem` table stays so stored rows survive; its views and routes were removed.

Entry points for other apps: none.

## Main models

`RoadmapItem`.

## API routes and permission actions

None.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: none.

## Constants

No numeric limits of its own.

## Calls

No other app.

## Called by

No other app.

## When its module is off

The app cannot be left out of a deployment (the public roadmap page).

## Tests

`backend/tests/roadmap/`.

Run them with `./scripts/dev.sh test --area platform`.
