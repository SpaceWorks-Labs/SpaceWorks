# printing

## Owns

Nothing at runtime. The old print queue moved to `machines`; only the historical migrations remain so existing
databases still upgrade.

Entry points for other apps: none.

## Main models

None.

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

The app cannot be left out of a deployment (legacy print queue kept inside the machines stack).

## Tests

No folder of its own yet; the shared suites under `backend/tests/` cover it.

Run them with `./scripts/dev.sh test --area machine_service`.
