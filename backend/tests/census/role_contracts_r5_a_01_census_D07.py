"""R5 lane A shard 01: events resource gates.

* `grant manage_events`: `event_authority.get_event/require` (a RESOURCE gate: the tenant action OR a per-event staff
  grant; catalogue roles hold no grants, so the base action decides them) reached first, directly or through
  `_manageable_event/_manageable_registration`; later `event_authority.can(...)` branches only narrow the output.
* booking decision / replacement: `booking_decision_access.authorized_event` demands BOTH tenant roles
  (manage_events and manage_bookings), standing without either is 403 via `deny_local` (593(1)), modules first.
* machine-use event routes: `_event` now answers 403 (not 404) to standing without the event authority (593(1)).
"""
_G = (("grant", ("manage_events",)),)
_BOTH = (("all", ("manage_events",)), ("all", ("manage_bookings",)))
_E = "apps.events."

ROWS = (
    (_E + "views_event_surface_settings", "EventReportSwitchesView", "GET", (("all", ("manage_events",)),)),
    # 1290 sweep: draft creation needs event authority, and booking authority only decides the nested room result; backend/apps/events/views_event_with_room.py:71-90 and venue_step.py:124-147
    (_E + "views_event_with_room", "EventWithRoomView", "POST", (("all", ("manage_events",)),)),
    (_E + "views_admin_registrations", "EventRegistrationMarkAttendedView", "POST", _G),
    (_E + "views_badges", "EventBadgePdfView", "POST", _G),
    (_E + "views_checkin", "EventCheckInResolveView", "POST", _G),
    (_E + "views_speakers", "EventSpeakerInviteView", "POST", _G),
    (_E + "views_speakers", "EventSpeakerListView", "POST", _G),
    (_E + "views_booking_decision", "EventBookingDecisionView", "GET POST", _BOTH),
    (_E + "views_booking_decision_replacement", "EventBookingReplacementView", "POST", _BOTH),
    (_E + "views_machine_use_event", "EventMachineUseView", "GET", _G),
    (_E + "views_machine_use_event", "EventMachineUseCostView", "POST", _G),
    (_E + "views_venue_panel", "EventVenuePanelView", "GET", _G),
    (_E + "programme.views", "ReadinessView", "GET", _G),
    (_E + "certificates.views", "PrintCreateView", "POST", _G),
)
