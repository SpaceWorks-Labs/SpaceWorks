# forms_quiz

## Owns

Membership quizzes: versioned questions, attempts and grading.

Entry points for other apps: `services_quiz.create_quiz`, `services_attempts.submit_attempt`,
`services_attempts.grade_attempt`.

## Main models

`Quiz`, `FormVersion`, `QuizAttempt`.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/admin/makerspaces/{makerspace_id}/quizzes` | 9 | `MANAGE_MEMBERS` |
| `/api/v1/member/makerspaces/{makerspace_id}/quizzes` | 3 | no staff action named in the view |
| `/api/v1/admin/makerspaces/{makerspace_id}/quiz-attempts` | 2 | `MANAGE_MEMBERS` |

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

Its limits: `RESULT_CAP` (2,000).

## Calls

`accounts`, `admin_api`, `audit`, `encryption`, `forms_schema`, `machines`, `makerspaces`, `operations`,
`tenant_migration`.

## Called by

`admin_api`, `machines`, `makerspaces`, `operations`.

## When its module is off

The app cannot be left out of a deployment (membership.quizzes is a capability; encrypted quiz answers must stay
readable, exportable and erasable).

## Tests

`backend/tests/forms_quiz/`.

Run them with `./scripts/dev.sh test --area forms`.
