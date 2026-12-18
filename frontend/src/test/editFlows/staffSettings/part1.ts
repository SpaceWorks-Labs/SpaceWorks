import type { EditFlow } from "../types";

export const flows: Record<string, EditFlow> = {
  "features/staff/BookingStaffInvitePage.tsx": {
    flow: "Redeem a booking-helper invitation and open the scoped console.",
    states: {
      "signed-in redemption": ["features/staff/BookingStaffInvitePage.test.tsx > captures the fragment, redeems, and opens the helper workspace without signing out"],
      "wrong email blocks elevation": ["features/staff/BookingStaffInvitePage.test.tsx > shows unavailable, email and authority failures without elevating the session"],
      "outage, retained invitation and permission": ["features/staff/__conditions__/StaffSettingsActions.conditions.test.tsx > keeps a booking invite after an outage and withholds Retry when acceptance is forbidden"],
      "sign-in required": ["features/staff/BookingStaffInvitePage.test.tsx > uses the account sign-in flow before redemption"],
      "cancellation": ["features/staff/BookingStaffInvitePage.test.tsx > clears the pending token on cancellation with session=%s"],
      "reload after sign-in redirect": ["features/staff/BookingStaffInvitePage.oidc.test.tsx > retains the invitation through a redirect and consumes the callback with accounts off=%s"],
      "reload without sign-out": ["features/staff/BookingStaffInvitePage.test.tsx > restores the fragment-stripped token after a normal reload and redeems it"],
      "version": { na: "Redemption takes the invitation secret, which the server consumes once." },
    },
  },
  "features/staff/BroadcastComposer.tsx": {
    flow: "Confirm and queue an announcement to an eligible member segment.",
    states: {
      "request and receipt": ["features/staff/BroadcastComposer.test.tsx > submits named segment choices and renders the eligible-recipient receipt"],
      "confirmation and pending": ["features/staff/BroadcastComposer.confirm.test.tsx > describes the segment and sends only after confirmation"],
      "cancel, outage and permission": ["features/staff/__conditions__/StaffSettingsActions.conditions.test.tsx > cancels a broadcast before writing and offers Retry only for the outage"],
      "title validation": ["features/staff/__conditions__/StaffSettingsActions.conditions.test.tsx > returns a rejected announcement title to the title field"],
      "feature off": ["features/staff/__conditions__/StaffSettingsActions.conditions.test.tsx > keeps broadcast sending disabled when the feature is off"],
      "version": { na: "The broadcast is a new announcement and submits no existing revision." },
    },
  },
  "features/staff/ChangePasswordGate.tsx": {
    flow: "Replace the initial password before gaining access to the console.",
    states: {
      "save, mismatch and field refusal": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > keeps the password gate closed on mismatch or field refusal and advances after one valid write"],
      "tenant module": { na: "The password gate is account-level and applies across all spaces." },
      "version": { na: "The server validates the current password before changing it." },
    },
  },
  "features/staff/HoldRequestDialog.tsx": {
    flow: "Put a pending membership application on hold with a note and optional resume date.",
    states: {
      "save, cancel, pending and notice": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > confirms the hold consequence, cancels without writing, and submits the trimmed note once"],
      "state, permission, gate and concealed refusals": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > keeps the hold draft and shows the %s %s refusal without Retry"],
      "hold deadline validation": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > puts a refused hold deadline on its date field and keeps the note"],
      "version": { na: "The server checks the application state under lock without a submitted revision." },
    },
  },
  "features/staff/KioskStationSettings.tsx": {
    flow: "Create or disable a kiosk station and manage its PIN.",
    states: {
      "create and one-time PIN": ["features/staff/KioskStationSettings.test.tsx > creates a Station and shows its PIN once from the mutation result"],
      "rotation consequence": ["features/staff/KioskStationSettings.test.tsx > asks before rotating a live station's PIN and labels the station kind (DEEP-UX-4)"],
      "name validation": ["features/staff/__conditions__/StaffSettingsActions.conditions.test.tsx > places invalid kiosk station names on the name field and hides Retry after a refusal"],
      "confirm disable and refresh": ["features/staff/__conditions__/StaffSettingsActions.conditions.test.tsx > requires confirmation to disable the chosen kiosk station and refreshes the station list"],
      "permission and feature off": ["features/staff/__conditions__/StaffSettingsActions.conditions.test.tsx > disables kiosk creation after the %s %s refusal"],
      "version": { na: "Station PIN operations identify the station and never submit the returned PIN version." },
    },
  },
  "features/staff/LoanReservationPolicySettings.tsx": {
    flow: "Set pickup, reservations and waitlist timing.",
    states: {
      "save and refresh policy": ["features/staff/LoanReservationPolicySettings.test.tsx > loads and saves pickup and waitlist timing with PUT"],
      "settings authority refusal": ["features/staff/LoanReservationPolicySettings.test.tsx > shows a settings-authority refusal"],
      "field validation, outage and permission": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > places a server field error and distinguishes an outage from a refusal for %s"],
      "version": { na: "The timing endpoint replaces settings and does not take an expected version." },
    },
  },
  "features/staff/MakerspaceBookingRulesSettings.tsx": {
    flow: "Edit booking durations, lead times, buffers, approval and cancellation rules per resource.",
    states: {
      "rule save, validation and refresh": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > writes the booking rule envelope, locates field errors, and refreshes the booking lists after save"],
      "permission, module off and concealed reads": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > shows booking rules refusal %s %s without retry or save"],
      "version": { na: "The bookable-space rules serializer does not accept an expected version." },
    },
  },
  "features/staff/MakerspaceBookingSettings.tsx": {
    flow: "Toggle requester emails and allow reversal through the settings notification.",
    states: {
      "toggle, exact patch, pending and refresh": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > patches only the requester-email switch and refreshes settings and bookings"],
      "outage and permission refusal": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > offers Retry for an outage but no Retry after the 403 on %s"],
      "fields": { na: "The only submitted value is a boolean selected by one checkbox." },
      "version": { na: "The makerspace PATCH changes one default and accepts no expected version." },
    },
  },
  "features/staff/MakerspaceFilamentSettings.tsx": {
    flow: "Choose the filament weight at which to add a low-stock to-buy item.",
    states: {
      "single-field patch, field errors and refresh": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > sends the exact PATCH and puts a refused value on its field for %s"],
      "outage and permission refusal": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > offers Retry for an outage but no Retry after the 403 on %s"],
      "version": { na: "The makerspace PATCH changes one threshold without an expected version." },
    },
  },
  "features/staff/MakerspaceGeofenceSettings.tsx": {
    flow: "Set the presence geofence centre, radius and enabled state.",
    states: {
      "geofence patch, field errors and refresh": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > sends the exact PATCH and puts a refused value on its field for %s"],
      "outage and permission refusal": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > offers Retry for an outage but no Retry after the 403 on %s"],
      "check-in consequences": ["features/staff/MakerspaceGeofenceSettings.test.tsx > explains the hard self check-in rule, GPS limits and the staff/kiosk alternative"],
      "version": { na: "The makerspace PATCH takes the geofence fields without an expected version." },
    },
  },
  "features/staff/MakerspaceLoanPolicySettings.tsx": {
    flow: "Set borrower limits, renewal options, reminder offsets and escalation timing.",
    states: {
      "policy save and settings refresh": ["features/staff/MakerspaceLoanPolicySettings.test.tsx > saves the policy with signed offsets and refreshes settings"],
      "offset validation": ["features/staff/MakerspaceLoanPolicySettings.test.tsx > rejects duplicated offsets before making a request"],
      "module off": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > shows a typed return-policy module refusal without a save or Retry"],
      "field validation, outage and permission": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > places a server field error and distinguishes an outage from a refusal for %s"],
      "per-feature inputs": ["features/staff/MakerspaceLoanPolicySettings.features.test.tsx > hides disabled controls, restores each feature independently and retains stored values on save"],
      "account-only self-renewal": ["features/staff/MakerspaceLoanPolicySettings.selfRenewal.test.tsx > lets the Space Manager turn on self-renewal for account-only borrowers"],
      "self-renewal authority": ["features/staff/MakerspaceLoanPolicySettings.selfRenewal.test.tsx > hides the switch from anyone but the Space Manager"],
      "version": { na: "The return-policy endpoint accepts settings without an expected version." },
    },
  },
  "features/staff/MakerspaceLoanSettings.tsx": {
    flow: "Set legacy fees, deposits and timing for tool loans.",
    states: {
      "payment-settings patch": ["features/staff/MakerspaceLoanSettings.test.tsx > loads the six loan fields and saves them through the payment-settings endpoint"],
      "invalid money and durations": ["features/staff/MakerspaceLoanSettings.test.tsx > refuses negative money, fractional days and does not call the API"],
      "field validation, outage and permission": ["features/staff/__conditions__/StaffSettingsForms.conditions.test.tsx > places a server field error and distinguishes an outage from a refusal for %s"],
      "pricing module enabled": ["features/staff/MakerspaceLoanSettings.test.tsx > points at Settings > Pricing > Inventory instead of editing the loan fields"],
      "version": { na: "The legacy payment settings endpoint accepts no expected version." },
    },
  },
  "features/staff/SavedViewsMenu.tsx": {
    flow: "Save, restore, rename and delete personal or shared staff list views.",
    states: {
      "personal save and restore": ["features/staff/SavedViewsMenu.test.tsx > restores server state and saves a personal view to the selected makerspace"],
      "field validation and permission": ["features/staff/panels/__conditions__/StaffReportEdits.conditions.test.tsx > keeps the saved list view draft through validation and shows a permission refusal without Retry"],
      "manager sharing": ["features/staff/SavedViewsMenu.test.tsx > lets a manager publish a view to the makerspace"],
      "event-scoped presets": ["features/staff/eventOperationsStaff.test.tsx > keeps views per event, offers counted presets and saves the event with the view"],
      "rename": ["features/staff/eventOperationsStaff.test.tsx > renames a view from Manage views"],
      "delete and page recovery": ["features/staff/SavedViewsMenu.test.tsx > returns to page one after deleting the final view on a later page"],
      "delete confirmation and pending": ["features/staff/__conditions__/SavedViewsMenu.conditions.test.tsx > names the saved view, waits for confirmation and sends one delete while pending"],
      "cancel deletion": ["features/staff/__conditions__/SavedViewsMenu.conditions.test.tsx > cancels deleting the saved view without sending a write"],
      "delete refusal and outage": [
        "features/staff/__conditions__/SavedViewsMenu.conditions.test.tsx > shows saved view deletion refusal %s %s without Retry",
        "features/staff/__conditions__/SavedViewsMenu.conditions.test.tsx > retries an outage for the same confirmed saved view",
      ],
      "version": { na: "Saved list views are written by identifier with no expected version." },
    },
  },
  "features/staff/analytics/PublicFirebaseSettings.tsx": {
    flow: "Configure or clear the platform Firebase web settings.",
    states: {
      "save the configuration": ["features/staff/analytics/PublicFirebaseSettings.test.tsx > loads public configuration and saves the complete envelope through staffRequest"],
      "required fields": ["features/staff/analytics/PublicFirebaseSettings.test.tsx > requires mandatory public fields and surfaces a server validation failure"],
      "reauthentication refusal": ["features/staff/analytics/PublicFirebaseSettings.test.tsx > uses the shared staff request path for reauthentication and reports a rejected write"],
      "confirm clear": ["features/staff/analytics/PublicFirebaseSettings.test.tsx > asks before clearing the platform-wide settings and names what stops (UX-B 1.0.0)"],
      "nested field validation": ["features/staff/__conditions__/StaffSettingsActions.conditions.test.tsx > puts nested Firebase validation on the project field without Retry"],
      "cancel clear, outage and permission": ["features/staff/__conditions__/StaffSettingsActions.conditions.test.tsx > cancels clearing Firebase before writing, retries an outage, and shows the 403 refusal"],
      "tenant module": { na: "This preference is platform-wide and is managed by the platform operator." },
      "version": { na: "The Firebase web endpoint replaces the configuration envelope without a version." },
    },
  },
};
