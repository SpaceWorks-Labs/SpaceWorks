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

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/public/{makerspace_slug}/my-bookings` | 10 | decided in the view, by space, record or role: see [views_confirmation.py](views_confirmation.py), [views_feed.py](views_feed.py), [views_member.py](views_member.py) and 2 more |
| `/api/v1/public/{makerspace_slug}/spaces` | 6 | decided in the view, by space, record or role: see [views_public.py](views_public.py), [views_website_public.py](views_website_public.py) |
| `/api/v1/admin/spaces/{pk}/arrival` | 5 | decided in the view, by space, record or role: see [views_arrival.py](views_arrival.py), [views_passes.py](views_passes.py), [views_queue.py](views_queue.py) |
| `/api/v1/admin/spaces/{pk}/bookings` | 4 | decided in the view, by space, record or role: see [views_admin_booking_availability.py](views_admin_booking_availability.py), [views_admin_booking_list.py](views_admin_booking_list.py), [views_admin_booking_quote.py](views_admin_booking_quote.py) and 1 more |
| `/api/v1/admin/spaces/{pk}/photos` | 4 | decided in the view, by space, record or role: see [views_gallery.py](views_gallery.py) |
| `/api/v1/admin/spaces/{pk}/website` | 4 | decided in the view, by space, record or role: see [views_website_admin.py](views_website_admin.py) |
| `/api/v1/admin/spaces/{pk}/broadcasts` | 3 | decided in the view, by space, record or role: see [views_broadcasts.py](views_broadcasts.py) |
| `/api/v1/admin/spaces/{pk}/image` | 3 | decided in the view, by space, record or role: see [views_admin_space_detail.py](views_admin_space_detail.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/organizations` | 2 | decided in the view, by space, record or role: see [views_organization_hours.py](views_organization_hours.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/spaces` | 2 | decided in the view, by space, record or role: see [views_equipment_picker.py](views_equipment_picker.py) |
| `/api/v1/admin/organizations/{pk}/hours-bank` | 2 | decided in the view, by space, record or role: see [views_organization_hours_org.py](views_organization_hours_org.py) |
| `/api/v1/admin/spaces/{pk}/organization-bookings` | 2 | decided in the view, by space, record or role: see [views_organization_booking.py](views_organization_booking.py) |

40 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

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
