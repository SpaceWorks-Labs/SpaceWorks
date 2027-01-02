# forms_schema

## Owns

The shared custom form engine: question types, conditions, validation, saved-detail prefill and version differences.
It stores nothing. Not an installed Django app.

Entry points for other apps: `submission.validate_submission`, `CustomFormSchemaField`, `StoredFormField` and
`questions.form_questions` / `badge_questions` (the question list of either form version).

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

Its limits: `MAX_INPUT` (2,000), `MAX_SECTIONS` (20).

## Calls

`core`, `payments`.

## Called by

`accounts`, `admin_api`, `bookings`, `event_reimbursements`, `events`, `forms_quiz`, `id_programmes`, `makerspaces`,
`member_answers`.

## When its module is off

This is a library, not a switchable module. It is always present.

## Tests

`backend/tests/forms_schema/`.

Run them with `./scripts/dev.sh test --area forms`.
