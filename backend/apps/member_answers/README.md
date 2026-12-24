# member_answers

## Owns

The encrypted answers members give to a space's own questions, whether they are complete, and the reminders to finish
them.

Entry points for other apps: `services.save_details`.

## Main models

`MemberAnswer`, `MemberDetailsReminder`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/member/makerspaces/{makerspace_id}/details` | 1 | signed-in person |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. The actions are the ones the
view itself names; a service may check more. "Public" means no sign-in; such a route may still need a signed link, a
code or a key. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: none.

## Constants

Its limits: `MAX_CANDIDATES` (5,000), `MAX_ROUNDS` (3).

## Calls

`accounts`, `audit`, `core`, `encryption`, `forms_schema`, `groupings`, `hardware_requests`, `integrations`,
`makerspaces`, `operations`, `tenant_migration`.

## Called by

`accounts`, `admin_api`, `makerspaces`.

## When its module is off

The app cannot be left out of a deployment (encrypted member answers must stay readable, exportable and erasable;
tombstoning would strand them).

## Tests

`backend/tests/member_answers/`.

Run them with `./scripts/dev.sh test --area forms`.
