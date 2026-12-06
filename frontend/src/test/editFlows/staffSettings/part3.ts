import type { EditFlow } from "../types";

export const flows: Record<string, EditFlow> = {
  "features/staff/panels/OperationsReportExports.tsx": {
    flow: "Download an allowed file format with the selected report's own filters.",
    states: {
      "scoped report export": ["features/staff/panels/OperationsReportExports.test.tsx > uses the clicked report's grain and filters even before selection updates"],
      "allowed formats and scheduling": ["features/staff/panels/OperationsReportExports.test.tsx > offers only allowed formats and never schedules an unschedulable report"],
      "permission and outage": ["features/staff/panels/__conditions__/StaffReportEdits.conditions.test.tsx > keeps the selected export format on Retry and withholds Retry for a 403"],
      "mutation fields and version": { na: "An export downloads an immutable result and sends neither editable fields nor an expected version." },
    },
  },
  "features/staff/panels/ReportSchedules.tsx": {
    flow: "Create, pause, run or remove a scheduled report delivery.",
    states: {
      "listing and run-now receipt": ["features/staff/panels/ReportSchedules.test.tsx > lists schedules with next and last run and runs one now, linking the file"],
      "skipped run refusal": ["features/staff/panels/ReportSchedules.test.tsx > reports a skipped run instead of a raw 409"],
      "create, pause and confirmed delete": ["features/staff/panels/ReportSchedules.test.tsx > creates a schedule from the form, pauses and deletes after confirmation"],
      "delete cancel, outage and permission": ["features/staff/panels/__conditions__/StaffReportEdits.conditions.test.tsx > cancels schedule deletion and retries only the outage inside confirmation"],
      "delivery destination required": ["features/staff/panels/ReportSchedules.test.tsx > requires a destination or an email, like the serializer"],
      "version": { na: "Schedule mutations act on the schedule identifier and take no expected version." },
    },
  },
  "features/staff/panels/ServerReportViews.tsx": {
    flow: "Save, load and delete personal or shared report views with filters and columns.",
    states: {
      "save exact form and refresh": ["features/staff/panels/ServerReportViews.test.tsx > saves report filters and columns on the server and refreshes the list"],
      "shared view is reauthorized": ["features/staff/panels/ServerReportViews.test.tsx > reauthorizes a shared view on open and displays a revoked-owner error"],
      "confirmed delete": ["features/staff/panels/ServerReportViews.test.tsx > deletes a saved report and refreshes server state"],
      "delete cancel and concealed refusal": ["features/staff/panels/__conditions__/StaffReportEdits.conditions.test.tsx > cancels report view deletion, then keeps a concealed refusal inside confirmation"],
      "version": { na: "The report view API saves and deletes without an expected version." },
    },
  },
  "features/staff/spacePhotosApi.ts": {
    flow: "Upload, caption, reorder and remove place photos from a bookable resource.",
    states: {
      "staged upload and public cache refresh": ["features/staff/__conditions__/StaffSettingsHooks.conditions.test.tsx > uploads the place photo to staging before attaching and refreshes public projections"],
      "exact caption, order and delete payloads": ["features/staff/__conditions__/StaffSettingsHooks.conditions.test.tsx > updates the caption and order and removes the selected place photo"],
      "confirmed removal and scope": ["features/staff/__conditions__/StaffSettingsHooks.conditions.test.tsx > cancels place-photo removal before any write and makes read-only galleries inert"],
      "concealed refusal and refresh": ["features/staff/__conditions__/StaffSettingsHooks.conditions.test.tsx > preserves a concealed place photo refusal and refreshes the gallery"],
      "version": { na: "The gallery writes individual fields or the full order without an expected version." },
    },
  },
  "features/staff/units/ImportReviewQueue.tsx": {
    flow: "Approve or reject imported member rows held for a unit lead's review.",
    states: {
      "approve and reject": ["features/staff/units/UnitQueuesAndSwitches.test.tsx > approves and rejects held rows for the unit lead"],
      "reject consequence": ["features/staff/units/ImportReviewQueue.test.tsx > names the row and says no invitation is sent before rejecting"],
      "cancel": ["features/staff/units/ImportReviewQueue.test.tsx > sends nothing when cancelled"],
      "refused review": ["features/staff/units/ImportReviewQueue.test.tsx > shows the refusal inside the dialog and keeps the row waiting"],
      "outage retry and refresh": ["features/staff/units/__conditions__/UnitWrites.conditions.test.tsx > retries the same import rejection after an outage and refreshes the queue on success"],
      "empty or switched off": ["features/staff/units/UnitQueuesAndSwitches.test.tsx > says when nothing is waiting, and disappears while units are off"],
      "version": { na: "Review checks the row's held state and accepts no expected version." },
    },
  },
  "features/staff/units/MemberUnitField.tsx": {
    flow: "Assign a member to a unit or change the member's existing assignment.",
    states: {
      "save and scope refusal": ["features/staff/units/MemberUnitField.test.tsx > moves a member into a unit and explains a refusal outside the caller's unit"],
      "outage and permission": ["features/staff/units/__conditions__/UnitWrites.conditions.test.tsx > keeps the chosen unit on Retry and withholds Retry after a 403 for %s"],
      "feature off": ["features/staff/units/MemberUnitField.test.tsx > is absent while member units are off"],
      "version": { na: "The assignment endpoint submits a unit identifier rather than a versioned member record." },
    },
  },
  "features/staff/units/PlanUnitsField.tsx": {
    flow: "Choose the units that may use a membership plan.",
    states: {
      "save selected units and inherit child inclusion": ["features/staff/units/PlanUnitsField.test.tsx > shows sub-units as included through a ticked parent and saves only the ticked units"],
      "outage and permission": ["features/staff/units/__conditions__/UnitWrites.conditions.test.tsx > keeps the chosen unit on Retry and withholds Retry after a 403 for %s"],
      "feature off": ["features/staff/units/__conditions__/UnitWrites.conditions.test.tsx > hides the plan unit editor when membership units are off"],
      "version": { na: "The plan unit assignment replaces an ID list without an expected version." },
    },
  },
  "features/staff/units/StaffUnitScopeField.tsx": {
    flow: "Limit a staff member to a unit or lift the limit.",
    states: {
      "set and remove the limit": ["features/staff/units/StaffUnitScopeField.test.tsx > limits a staff member to a unit and lifts the limit again"],
      "outage and permission": ["features/staff/units/__conditions__/UnitWrites.conditions.test.tsx > keeps the chosen unit on Retry and withholds Retry after a 403 for %s"],
      "feature off": ["features/staff/units/StaffUnitScopeField.test.tsx > is absent while unit-scoped staff is off"],
      "version": { na: "The scope endpoint changes a single unit assignment without an expected version." },
    },
  },
  "features/staff/units/UnitEditDialog.tsx": {
    flow: "Create or edit the name, order and payment instructions for a member unit.",
    states: {
      "create top-level unit": ["features/staff/units/UnitsSettings.test.tsx > shows the tree in order with codes and level names, and creates a top-level unit"],
      "name field validation": ["features/staff/__conditions__/fieldErrors400.inventoryMembers.conditions.test.tsx > UnitEditDialog puts a refused name on the Name field"],
      "edit, preserve unit code and retry outage": ["features/staff/units/__conditions__/UnitWrites.conditions.test.tsx > edits an existing unit without rewriting its unchanged code, and retries the outage"],
      "version": { na: "The unit create and edit endpoints accept no expected version." },
    },
  },
  "features/staff/units/UnitLevelsEditor.tsx": {
    flow: "Name the levels in the member unit hierarchy.",
    states: {
      "template and exact level names": ["features/staff/units/UnitsSettings.test.tsx > fills level names from a template"],
      "existing level in use refusal": ["features/staff/units/__conditions__/UnitWrites.conditions.test.tsx > keeps the removed-level draft but offers no Retry when the level is in use"],
      "version": { na: "The hierarchy level endpoint replaces the names without an expected version." },
    },
  },
  "features/staff/units/UnitSwitchesSettings.tsx": {
    flow: "Switch member units or unit-scoped staff authority on and off.",
    states: {
      "dependency and combined disable": ["features/staff/units/UnitQueuesAndSwitches.test.tsx > offers unit-scoped staff only with units on, and turns both off together"],
      "outage and permission": ["features/staff/units/__conditions__/UnitWrites.conditions.test.tsx > retries unit switch outages and leaves the saved switches checked on refusal"],
      "version": { na: "These capability switches patch boolean settings with no expected version." },
    },
  },
  "features/staff/units/UnitsSettings.tsx": {
    flow: "View and manage the unit tree, including moving and archiving units.",
    states: {
      "hierarchy and add flow": ["features/staff/units/UnitsSettings.test.tsx > shows the tree in order with codes and level names, and creates a top-level unit"],
      "archive confirmation and parent guard": ["features/staff/units/UnitsSettings.test.tsx > archives a unit after confirming, and refuses one with units beneath it"],
      "move depth refusal": ["features/staff/units/UnitsSettings.test.tsx > explains a refused move in plain words"],
      "scoped read-only or empty tree": ["features/staff/units/UnitsSettings.test.tsx > is read-only for a unit-scoped caller and offers the first unit when the tree is empty"],
      "feature off": ["features/staff/units/UnitsSettings.test.tsx > renders nothing while the switch is off"],
      "version": { na: "Unit move and archive writes consume identifiers without an expected version." },
    },
  },
  "features/staff/useConsoleSession.ts": {
    flow: "Sign in or restore a console session and handle a restricted account.",
    states: {
      "restore race after successful sign-in": ["features/staff/useConsoleSession.restore.test.tsx > a correct sign-in is not undone by a session restore that was already waiting"],
      "failed restore": ["features/staff/useConsoleSession.restore.test.tsx > with no sign-in in between, a failed restore still signs the person out"],
      "restricted sign-in": ["features/staff/useConsoleSession.accountLimited.test.tsx > records the refusal when a sign-in lands on a restricted account"],
      "restricted restored session": ["features/staff/useConsoleSession.accountLimited.test.tsx > records it on a session restore too, and sign-out clears it"],
      "module and version": { na: "Console sign-in is platform-wide and uses credentials instead of a record revision." },
    },
  },
};
