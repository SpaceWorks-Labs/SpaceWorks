# member_answers

## Owns

The encrypted answers members give to a space's own questions, whether they are complete, and the reminders to finish
them.

Entry points for other apps: `services.save_details`.

## Main models

`MemberAnswer`, `MemberDetailsReminder`.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/member/makerspaces/{makerspace_id}/details` | 1 | no staff action named in the view |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A route without a staff action
is public, belongs to the signed-in person, is superadmin-only, or checks its authority deeper in a service: read the
view.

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
