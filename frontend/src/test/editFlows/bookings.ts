import type { AreaRegistry } from "./types";

/** UI-EDIT-A edit flows for bookings (decisions 1121-1123). A pending entry is a known gap; map its states and lower the ceiling. */
export const registry: AreaRegistry = {
  area: "bookings",
  owner: "UI-EDIT-A",
  owns: [
    "features/staff/bookingsApi.ts",
    "features/staff/staffBookingApi.ts",
    "features/staff/bookingQueueApi.ts",
    "features/staff/bookingToolsApi.ts",
    "features/staff/bookingPassApi.ts",
    "features/staff/bookingBroadcastsApi.ts",
    "features/staff/bookingReportsApi.ts",
    "features/staff/BookingArrivalScanner.tsx",
    "features/staff/StaffOrganizationBookingForm.tsx",
    "features/bookings/BookingCalendar.tsx",
    "features/bookings/BookingConfirmation.tsx",
    "features/bookings/BookingReschedule.tsx",
    "features/bookings/MyBookings.tsx",
    "features/bookings/bookingConfirmationApi.ts",
    "features/bookings/bookingWebsiteApi.ts",
    "features/bookings/publicBookingsApi.ts",
  ],
  pendingCeiling: 0,
  flows: {
    "features/bookings/BookingCalendar.tsx": {
      "flow": "Member issues, rotates or revokes the private booking calendar link",
      "states": {
        "no link yet": [
          "features/bookings/BookingCalendar.states.test.tsx > offers to create a calendar link when none is enabled, and no revoke"
        ],
        "link created then revoked": [
          "features/bookings/BookingCalendar.test.tsx > shows a newly issued private link and clears it after revocation"
        ],
        "link enabled: rotate": [
          "features/bookings/BookingCalendar.states.test.tsx > offers rotate and revoke when a link is enabled, and rotating shows the new private URL"
        ],
        "revoke refused": [
          "features/bookings/BookingCalendar.states.test.tsx > shows a refused revoke and keeps the link"
        ],
        "owner changed / late response": [
          "features/bookings/BookingCalendar.test.tsx > conceals a private URL on owner change and ignores a late issue response after returning",
          "features/bookings/BookingCalendar.test.tsx > keeps the issued link on a same-owner refresh"
        ],
        "denied 401/403/404": [
          "features/bookings/BookingCalendar.states.test.tsx > hides the whole control when the server answers %s"
        ]
      }
    },
    "features/bookings/BookingConfirmation.tsx": {
      "flow": "Member's private booking confirmation: replace QR, download calendar, QR and pass",
      "states": {
        "plain booking (no QR, no pass)": [
          "features/bookings/BookingConfirmation.states.test.tsx > shows the status and time, and offers the calendar download but no QR or pass for a booking without them"
        ],
        "booking with QR: replace": [
          "features/bookings/BookingConfirmation.states.test.tsx > a booking with a QR can replace it, and reloads the confirmation"
        ],
        "arrived": [
          "features/bookings/BookingConfirmation.states.test.tsx > an arrived booking says arrival is recorded and completion is separate"
        ],
        "inside the cancellation window": [
          "features/bookings/BookingConfirmation.states.test.tsx > a booking inside the cancellation window points to My bookings"
        ],
        "pass available": [
          "features/bookings/BookingConfirmation.states.test.tsx > a booking with a printable pass offers the pass download from its own endpoint"
        ],
        "download refused": [
          "features/bookings/BookingConfirmation.states.test.tsx > a refused download shows the refusal"
        ],
        "confirmation refused / cancelled": [
          "features/bookings/BookingConfirmation.states.test.tsx > shows the load failure and no booking details when the confirmation is refused"
        ]
      }
    },
    "features/bookings/BookingReschedule.tsx": {
      "flow": "Member moves a booking to a new time inside the cancellation cutoff",
      "states": {
        "move saved on the space's clock": [
          "features/bookings/BookingReschedule.states.test.tsx > reads the new time on the space's clock and sends it as UTC"
        ],
        "conflict: slot occupied, editor stays open": [
          "features/bookings/BookingReschedule.test.tsx > keeps the editor open on conflict and refreshes booking and availability caches on success"
        ],
        "cutoff passed (409)": [
          "features/bookings/BookingReschedule.states.test.tsx > explains a refused move past the cancellation cutoff in the server's words and keeps the editor open"
        ],
        "eligibility refusal (membership lapsed)": [
          "features/bookings/BookingReschedule.states.test.tsx > turns an eligibility refusal into what to do next"
        ],
        "saving in flight": [
          "features/bookings/BookingReschedule.states.test.tsx > disables both buttons while the move is in flight"
        ],
        "keep current time": [
          "features/bookings/BookingReschedule.states.test.tsx > keeps the current time without sending anything"
        ]
      }
    },
    "features/bookings/MyBookings.tsx": {
      "flow": "Member cancels a booking, checks out of a visit, or opens reschedule/confirmation",
      "states": {
        "confirmed, inside cutoff: cancel": [
          "features/bookings/MyBookings.test.tsx > uses local time, confirms cancellation and refreshes member history and availability"
        ],
        "confirmed, cancel refused (cutoff passed)": [
          "features/bookings/MyBookings.test.tsx > shows a rejected cancellation and keeps the confirmation available for retry"
        ],
        "pending request: cancel": [
          "features/bookings/MyBookings.states.test.tsx > a pending request can still be cancelled and is not labelled confirmed"
        ],
        "cancelled / past: no cancel or reschedule": [
          "features/bookings/MyBookings.states.test.tsx > a cancelled booking shows the staff reason and offers no cancel or reschedule"
        ],
        "holds an event's room": [
          "features/bookings/MyBookings.states.test.tsx > warns that cancelling a booking holding an event's room removes it, and sends the confirmation flag"
        ],
        "409 booking_hosts_event": [
          "features/bookings/MyBookings.states.test.tsx > shows the event warning when the server refuses with booking_hosts_event on a row that did not carry the label"
        ],
        "can check out": [
          "features/bookings/MyBookings.states.test.tsx > a booking that can check out offers it, records the leave remark and refreshes the member area"
        ],
        "check-out refused": [
          "features/bookings/MyBookings.states.test.tsx > a refused check-out keeps the form open with the refusal inside"
        ],
        "already checked out": [
          "features/bookings/MyBookings.states.test.tsx > a past booking that was checked out shows the recorded outcome and no check-out"
        ],
        "account changed mid-edit": [
          "features/bookings/MyBookings.test.tsx > clears the previous owner's cached bookings and open editor when accounts change"
        ]
      }
    },
    "features/bookings/bookingConfirmationApi.ts": {
      "flow": "Replace a booking's private QR; download its PNG, calendar or pass",
      "states": {
        "QR replaced": [
          "features/bookings/bookingConfirmationApi.states.test.tsx > replaces the private QR and reloads the confirmation"
        ],
        "replace refused": [
          "features/bookings/bookingConfirmationApi.states.test.tsx > keeps the old QR and surfaces the refusal when replacing it is refused"
        ],
        "confirmation refused (not retried, not cached)": [
          "features/bookings/bookingConfirmationApi.states.test.tsx > does not retry or cache a confirmation the server refused"
        ],
        "download png / ics / pdf": [
          "features/bookings/bookingConfirmationApi.states.test.tsx > downloads the %s file from its own endpoint"
        ],
        "download refused": [
          "features/bookings/bookingConfirmationApi.states.test.tsx > downloads nothing when the file is refused"
        ]
      }
    },
    "features/bookings/bookingWebsiteApi.ts": {
      "flow": "Staff edit, release, and add images to a space's public booking page",
      "states": {
        "draft page saved": [
          "features/bookings/bookingWebsiteApi.states.test.tsx > saves page content at its revision, dropping the read-only image fields, and refreshes the public caches"
        ],
        "release / unrelease": [
          "features/bookings/bookingWebsiteApi.states.test.tsx > releases or unreleases at the revision the editor saw"
        ],
        "image upload / removal": [
          "features/bookings/bookingWebsiteApi.states.test.tsx > uploads an image as form data and removes one by id"
        ],
        "stale revision (409)": [
          "features/bookings/bookingWebsiteApi.states.test.tsx > surfaces a stale-revision refusal and refreshes nothing"
        ]
      }
    },
    "features/bookings/publicBookingsApi.ts": {
      "flow": "Member books a space (instant or request-for-approval)",
      "states": {
        "instant: confirmed": [
          "features/bookings/publicBookingsApi.states.test.tsx > an instant booking is confirmed: it refreshes the member area and the space's availability"
        ],
        "approval space: pending": [
          "features/bookings/publicBookingsApi.states.test.tsx > a request that awaits approval refreshes the member area but leaves availability alone"
        ],
        "refused: conflict / price changed / not a member": [
          "features/bookings/publicBookingsApi.states.test.tsx > a refused booking (%s) keeps the form's caches as they were"
        ]
      }
    },
    "features/staff/BookingArrivalScanner.tsx": {
      "flow": "Scan a booking QR at the door: confirm or reverse arrival, check out",
      "states": {
        "can arrive (resolved)": [
          "features/staff/BookingArrivalScanner.states.test.tsx > resolves a booking that can arrive and confirms it, refreshing the lists"
        ],
        "already arrived": [
          "features/staff/BookingArrivalScanner.states.test.tsx > offers only the reversal for a booking that already arrived, and records it"
        ],
        "cannot arrive yet (pending / outside window)": [
          "features/staff/BookingArrivalScanner.states.test.tsx > does not offer to confirm a booking the server says cannot arrive yet"
        ],
        "QR does not resolve": [
          "features/staff/BookingArrivalScanner.states.test.tsx > shows the refusal when the QR does not resolve, and offers another scan"
        ],
        "confirm refused": [
          "features/staff/BookingArrivalScanner.states.test.tsx > drops the resolved booking and says why when confirming is refused"
        ],
        "can depart (check-out)": [
          "features/staff/BookingArrivalScanner.states.test.tsx > shows the check-out form for a booking that can depart and records it"
        ],
        "pass print offered only when the server allows it": [
          "features/staff/BookingPassPrint.test.tsx > scanner offers print only when server projection allows it: %s"
        ]
      }
    },
    "features/staff/StaffOrganizationBookingForm.tsx": {
      "flow": "Staff book a space for an organization's partner event through one of its members",
      "states": {
        "organizations ready, booking created": [
          "features/staff/StaffOrganizationBookingForm.test.tsx > books a space for an organization through its contact member"
        ],
        "module off / choices refused": [
          "features/staff/StaffOrganizationBookingForm.states.test.tsx > says organizations are unavailable when the module is off and offers no form"
        ],
        "no organization linked": [
          "features/staff/StaffOrganizationBookingForm.states.test.tsx > says no organization is linked when the space has none"
        ],
        "organization with no member of the space": [
          "features/staff/StaffOrganizationBookingForm.states.test.tsx > explains an organization with no member of the space and keeps booking disabled"
        ],
        "end not after start": [
          "features/staff/StaffOrganizationBookingForm.states.test.tsx > keeps the button disabled while the end is not after the start"
        ],
        "booking awaits approval (pending)": [
          "features/staff/StaffOrganizationBookingForm.states.test.tsx > says a booking that awaits approval is requested, and refreshes the space caches"
        ],
        "conflict / refused": [
          "features/staff/StaffOrganizationBookingForm.states.test.tsx > shows the refusal inside the form, keeps the typed times and refreshes nothing"
        ]
      }
    },
    "features/staff/bookingBroadcastsApi.ts": {
      "flow": "Draft, send or cancel an email broadcast to a space's upcoming bookers",
      "states": {
        "compose draft": [
          "features/staff/bookingBroadcastsApi.states.test.tsx > saves a draft broadcast for the space and refreshes the history"
        ],
        "draft / queued / sending: queue or cancel": [
          "features/staff/bookingBroadcastsApi.states.test.tsx > sends the %s action for one broadcast and refreshes the history"
        ],
        "refused (window, validation)": [
          "features/staff/bookingBroadcastsApi.states.test.tsx > surfaces a refused draft and leaves the history alone"
        ]
      }
    },
    "features/staff/bookingPassApi.ts": {
      "flow": "Design the booking pass template, preview it, and print a booker's pass",
      "states": {
        "template saved": [
          "features/staff/bookingPassApi.test.tsx > keys by tenant/resource, saves and invalidates layout/resource caches"
        ],
        "save refused (overflow / permission)": [
          "features/staff/bookingPassApi.states.test.tsx > keeps the saved layout when saving the pass template is refused"
        ],
        "preview of an unsaved template": [
          "features/staff/bookingPassApi.states.test.tsx > renders a preview from the unsaved template without saving or invalidating"
        ],
        "template cannot be loaded": [
          "features/staff/bookingPassApi.states.test.tsx > shows the load failure instead of an empty designer when the template cannot be read"
        ],
        "print: arrived booking": [
          "features/staff/bookingPassApi.test.tsx > staff printing sends no override and caches no rendered PDF"
        ],
        "print: arrival reversed (refused)": [
          "features/staff/bookingPassApi.states.test.tsx > downloads nothing when printing a pass is refused after the arrival was reversed"
        ]
      }
    },
    "features/staff/bookingQueueApi.ts": {
      "flow": "Resolve a booking issue; record a staff check-out",
      "states": {
        "open issue resolved": [
          "features/staff/bookingQueueApi.states.test.tsx > resolves an open issue with the note and refreshes the queue, issues, space and report caches"
        ],
        "issue already resolved (refused)": [
          "features/staff/bookingQueueApi.states.test.tsx > keeps every cache untouched and exposes the refusal when resolving an issue fails"
        ],
        "arrived booking checked out": [
          "features/staff/bookingQueueApi.states.test.tsx > records a staff check-out on the space arrival endpoint and refreshes the queues"
        ],
        "check-out refused (not arrived / already out)": [
          "features/staff/bookingQueueApi.states.test.tsx > does not refresh anything when the check-out is refused"
        ]
      }
    },
    "features/staff/bookingReportsApi.ts": {
      "flow": "Export a space's booking reports (CSV/PDF) for a period; the report query is read-only",
      "states": {
        "export": [
          "features/staff/bookingReportsApi.states.test.tsx > exports a CSV for the resource and period without loading the report"
        ],
        "export refused": [
          "features/staff/bookingReportsApi.states.test.tsx > shows the refusal when the export is refused"
        ],
        "inverted period": [
          "features/staff/bookingReportsApi.states.test.tsx > does not load the report for an inverted period and says the period is invalid"
        ],
        "malformed report cell": [
          "features/staff/bookingReportsApi.states.test.tsx > rejects a report cell that is not a scalar before it reaches the table"
        ]
      }
    },
    "features/staff/staffBookingApi.ts": {
      "flow": "Staff create a booking for a member, a recurring series, or a house booking",
      "states": {
        "single booking for a member": [
          "features/staff/staffBookingApi.states.test.tsx > books once for a member and refreshes bookings, availability and reports"
        ],
        "recurring series": [
          "features/staff/staffBookingApi.states.test.tsx > uses the recurring endpoint when a count is given"
        ],
        "house booking (no member)": [
          "features/staff/staffBookingApi.states.test.tsx > sends a house booking with no member"
        ],
        "conflict: slot taken / price changed (409)": [
          "features/staff/staffBookingApi.states.test.tsx > surfaces a 409 %s and refreshes nothing"
        ]
      }
    },
    "features/staff/bookingToolsApi.ts": {
      "flow": "Edit a reservation (note, answers, time) from the staff booking drawer",
      "states": {
        "pending / confirmed, future": [
          "features/staff/BookingReservationEditor.states.test.tsx > a pending or confirmed future booking offers both edits",
          "features/staff/BookingReservationEditor.test.tsx > submits only current question IDs when an answer is edited after a question is removed"
        ],
        "confirmed, inside the cutoff": [
          "features/staff/BookingReservationEditor.states.test.tsx > a confirmed booking inside the cutoff keeps its note editable but not its time, and says why"
        ],
        "checked in": [
          "features/staff/BookingReservationEditor.states.test.tsx > a checked-in booking points to reversing the arrival"
        ],
        "cancelled / rejected / completed / no_show": [
          "features/staff/BookingReservationEditor.states.test.tsx > a %s booking is read-only and says why"
        ],
        "conflict: slot taken (409 booking_conflict)": [
          "features/staff/BookingReservationEditor.states.test.tsx > explains an overlapping slot, keeps the typed times and refreshes the bookings"
        ],
        "conflict: moved on (409 invalid_transition)": [
          "features/staff/BookingReservationEditor.states.test.tsx > names the rule a stale move hit and refreshes the booking"
        ],
        "validation 400": [
          "features/staff/BookingReservationEditor.states.test.tsx > places a 400 on the time field it belongs to"
        ]
      }
    },
    "features/staff/bookingsApi.ts": {
      "flow": "Decide a booking: approve, reject, cancel, complete, no-show, undo (plus space create/edit/deactivate)",
      "states": {
        "pending": [
          "features/staff/BookingQueue.test.tsx > rejects only with a reason and sends it"
        ],
        "confirmed, over": [
          "features/staff/BookingQueuePanel.queues.test.tsx > offers complete and no-show on a confirmed booking that is over, behind a confirmation"
        ],
        "conflict: decided elsewhere (409)": [
          "features/staff/BookingQueue.edit.test.tsx > keeps the reject dialog and its reason open on a refusal, shows it once inside, and refreshes the queue"
        ],
        "confirmed, cancel refused (space drawer)": [
          "features/staff/BookingDrawer.decision.test.tsx > keeps the cancel dialog and its reason when the cancel is refused, with the refusal inside"
        ],
        "space with upcoming bookings: deactivate / re-point (409 space_has_live_bookings)": [
          "features/staff/BookingDrawer.decision.test.tsx > explains a space edit refused for its upcoming bookings in plain words"
        ]
      }
    },
  },
};
