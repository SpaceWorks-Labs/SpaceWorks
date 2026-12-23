# bookings

## Owns

Bookable rooms and resources, reservations and their approval, check-in and departure, calendars, public booking pages
and messages to people who booked.

Entry points for other apps: `services_bookings.create_booking`, `services_transitions.cancel_booking`,
`admission.validate_admission`.

## Main models

`Booking`, `BookableSpace`, `BookingResourcePage`, `BookingBroadcast`, `BookingDepartureEvent`,
`BookingResourcePageAsset`, `BookableSpacePhoto`, `BookingBroadcastDelivery`, `BookingCalendarFeed`,
`BookingCheckInEvent`, `BookingConsumablePlanContext`, `BookingIssue`. The app has 21 models in all; these are the
ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/public/{makerspace_slug}/my-bookings` | 10 | no staff action named in the view |
| `/api/v1/public/{makerspace_slug}/spaces` | 6 | no staff action named in the view |
| `/api/v1/admin/spaces/{pk}/arrival` | 5 | `MANAGE_BOOKINGS` |
| `/api/v1/admin/spaces/{pk}/bookings` | 4 | `MANAGE_BOOKINGS` |
| `/api/v1/admin/spaces/{pk}/photos` | 4 | `MANAGE_BOOKINGS` |
| `/api/v1/admin/spaces/{pk}/website` | 4 | `MANAGE_BOOKINGS` |
| `/api/v1/admin/spaces/{pk}/broadcasts` | 3 | `MANAGE_BOOKINGS` |
| `/api/v1/admin/spaces/{pk}/image` | 3 | no staff action named in the view |
| `/api/v1/admin/makerspace/{makerspace_id}/organizations` | 2 | `MANAGE_BOOKINGS`, `MANAGE_MEMBERS` |
| `/api/v1/admin/makerspace/{makerspace_id}/spaces` | 2 | `MANAGE_BOOKINGS` |
| `/api/v1/admin/organizations/{pk}/hours-bank` | 2 | no staff action named in the view |
| `/api/v1/admin/spaces/{pk}/organization-bookings` | 2 | `MANAGE_BOOKINGS` |

40 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A route without a staff action is public, belongs to the signed-in person, is superadmin-only, or checks
its authority deeper in a service: read the view.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `bookings`.
- Switches under those modules: `payments.bookings`, `charges.bookings`, `bookings.recurring`, `bookings.api_read`,
`bookings.website`, `bookings.embed`, `bookings.passes`, `bookings.clone`, `bookings.staff_tools`,
`bookings.analytics`, `bookings.utilization_pdf`, `bookings.exports` and 6 more in the capability definitions of
`makerspaces`.
- Settings read: `BOOKING_READINESS_TAGOUT_CHECK`, `BOOKING_REQUIRE_LINKED_MACHINE_TYPE`, `PUBLIC_IMAGE_ALLOWED_MIME`,
`PUBLIC_IMAGE_BUCKET`, `PUBLIC_IMAGE_MAX_BYTES`, `STORAGE_CAPABILITIES_FILE`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_ADVANCE_DAYS` (3,650), `MAX_DURATION_MINUTES` (43,200), `MAX_LEAD_MINUTES` (525,600),
`MAX_PHOTOS_PER_SPACE` (12), `MAX_REASON` (1,000), `MAX_REMARK` (2,000).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `core`, `encryption`, `events`, `evidence`, `forms_schema`,
`groupings`, `hardware_requests`, `integrations`, `inventory`, `machines`, `maintenance`, `makerspaces`,
`managed_hosting`, `operations`, `organizations`, `payments`, `presence`, `separability`, `tenant_migration`.

## Called by

`accounts`, `admin_api`, `events`, `hardware_requests`, `integrations`, `inventory`, `machines`, `maintenance`,
`makerspaces`, `managed_hosting`, `operations`, `organizations`, `payments`, `presence`, `separability`,
`tenant_migration`.

## When its module is off

With `bookings` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. A deployment can leave the app out
completely by naming `bookings` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while tables,
migrations and purge plans stay.

## Tests

`backend/tests/bookings/`.

Run them with `./scripts/dev.sh test --area bookings`.
