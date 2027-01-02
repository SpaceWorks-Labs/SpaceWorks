# maker_formats

## Owns

Checks on uploaded maker files (3D models, drawings, boards, images and PDF): allowed types, size limits and content
signatures, without running the file. Not an installed Django app.

Entry points for other apps: the `validation` and `upload_policy` modules.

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

Its limits: `MAX_DIRECTORY` (1,048,576), `MAX_ENTRIES` (2,000), `MAX_EXPANSION` (1,073,741,824), `MAX_RANGE`
(1,048,576), `SIGNATURE_SNIFF_BYTES` (8,192).

## Calls

`evidence`.

## Called by

`accounts`, `devices`, `events`, `evidence`, `hardware_requests`, `inventory`, `machines`, `maintenance`,
`makerspaces`, `procurement`, `warranty`.

## When its module is off

This is a library, not a switchable module. It is always present.

## Tests

`backend/tests/maker_formats/`.

Run them with `./scripts/dev.sh test --area inventory`.
