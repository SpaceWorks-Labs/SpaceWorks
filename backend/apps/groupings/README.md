# groupings

## Owns

Ways to sort members (dimensions and values such as a course or a year), smart groups, and staff whose authority is
limited to some of those values.

Entry points for other apps: `scope.narrow`, `scope.value_in_scope`, `scope.rules_for`.

## Main models

`GroupingValue`, `GroupingDimension`, `EligibilityPolicy`, `MembershipGroupingValue`, `RequestGroupingValue`,
`SmartGroup`, `StaffGroupingScope`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspaces/{makerspace_id}/grouping-dimensions` | 5 | decided in the view, by space, record or role: see [views_structure.py](views_structure.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/smart-groups` | 6 | decided in the view, by space, record or role: see [views_smart.py](views_smart.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/grouping-values` | 3 | decided in the view, by space, record or role: see [views_structure.py](views_structure.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/eligibility` | 2 | decided in the view, by space, record or role: see [eligibility_views.py](eligibility_views.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/memberships` | 1 | decided in the view, by space, record or role: see [views_assign.py](views_assign.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/staff` | 1 | decided in the view, by space, record or role: see [views_assign.py](views_assign.py) |
| `/api/v1/member/makerspaces/{makerspace_id}/my-groupings` | 1 | signed-in person |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A permission is named only when
every route in the row always asks for it; for the rest, the linked view decides. "Public" means no sign-in; such a
route may still need a signed link, a code or a key.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: none.

## Constants

Its limits: `MAX_DIMENSIONS` (12), `MAX_NODES` (40), `MAX_OVERRIDES_PER_AREA` (200), `MAX_PYTHON_CANDIDATES` (5,000),
`MAX_PYTHON_LEAVES` (3), `MAX_SMART_GROUPS` (100), `MAX_VALUES` (500).

## Calls

`accounts`, `admin_api`, `audit`, `core`, `machines`, `makerspaces`, `organizations`, `tenant_migration`.

## Called by

`admin_api`, `bookings`, `events`, `hardware_requests`, `integrations`, `inventory`, `machines`, `makerspaces`,
`member_answers`, `operations`, `shop`.

## When its module is off

The app cannot be left out of a deployment (staff scope by grouping value narrows authority; tombstoning it would
silently widen what a scoped lead sees).

## Tests

`backend/tests/groupings/`.

Run them with `./scripts/dev.sh test --area auth`.
