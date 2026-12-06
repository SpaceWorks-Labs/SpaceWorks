import type { AreaRegistry } from "../types";

/** UI-EDIT-B edit flows for membership (decisions 1121-1123), part 2. Each entry is a flow with its states, or a pending gap. */
export const flows: AreaRegistry["flows"] = {
    "features/staff/groupings/StaffGroupingScopeField.tsx": { flow: "A staff member's grouping limit", states: {
      "summary": ["features/staff/groupings/groupingFields.test.tsx > says what the person sees"],
      "switch off": ["features/staff/groupings/groupingFields.test.tsx > is absent while grouping-scoped staff is off"],
      "saved": ["features/staff/groupings/groupingFields.test.tsx > picks values, shows the summary and saves the ids"],
    } },
    "features/staff/makerspaceSettingsSections.tsx": { flow: "Which settings sections exist, staff emails, print status recovery", states: {
      "role: manager vs area manager": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a manager sees the manager-only sections; an area manager does not"],
      "module off": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a module that is off has no section at all: email, bookings, events"],
      "telegram, superadmin": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > the Telegram bot settings show to a superadmin on a space with Telegram on, and to nobody else"],
      "telegram off": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > without Telegram on, a superadmin sees no bot settings"],
      "staff emails and invalidation": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > staff emails read On and switch off through one PATCH, then reload the settings"],
      "refused": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a refused staff email change is an alert with the server's sentence"],
      "double submit": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > the staff email switch is disabled while its change is in flight, so one click sends one PATCH"],
      "print recovery": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > the print status recovery policy shows only with the machine service module and sends the chosen policy"],
      "print recovery absent": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > without the machine service module the print recovery policy is absent"],
      "email section gate": ["features/staff/MakerspaceEmailSettings.test.tsx > has no Email sending settings section while the email module is off, and has it (bound to this space) while on"],
    } },
    "features/staff/memberImport/MemberImportWizard.tsx": { flow: "Import members from a file or sheet", states: {
      "dry run then apply": ["features/staff/memberImport/MemberImportWizard.test.tsx > maps, previews as a dry run, applies with staff choices and shows the result"],
      "sheet digest": ["features/staff/memberImport/SheetSource.test.tsx > previews and applies a sheet, sending the preview's digest back"],
    } },
    "features/staff/membershipLifecycle/BulkDecideBar.tsx": { flow: "Decide several join requests", states: {
      "approve ticked": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > only open requests can be ticked; Approve sends the ticked ids and says how many were done"],
      "reject confirm": ["features/staff/membershipLifecycle/lifecycleConditions.test.tsx > confirms a bulk reject, showing the reason applicants will read, before sending it"],
      "refused": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > a refused bulk reject shows the sentence inside its confirm dialog"],
      "nothing open": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > nothing is offered when no request is open"],
    } },
    "features/staff/membershipLifecycle/ErasureQueue.tsx": { flow: "Decide an erasure request", states: {
      "load failed": ["features/staff/membershipLifecycle/lifecycleConditions.test.tsx > shows a failed load as an error with Retry, not as 'No erasure requests'"],
      "approve confirmed": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > approving says it cannot be undone and sends once; Cancel sends nothing"],
      "reject needs a note": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > rejecting needs a note for the member, then sends it"],
      "decided first": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a request someone else decided first shows the sentence and the queue is read again"],
      "double submit": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a decision in flight is guarded and a decided row shows only its status"],
    } },
    "features/staff/membershipLifecycle/FinancialYearSetting.tsx": { flow: "Financial year start month", states: {
      "Space Manager changes it": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > the Space Manager changes the starting month; the month names are the app's, not hard-coded English"],
      "not the Space Manager": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > is read-only for anyone but the Space Manager"],
      "refused": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > a refused change shows in an alert"],
    } },
    "features/staff/membershipLifecycle/InviteLinksManager.tsx": { flow: "Multi-use invite links", states: {
      "created": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > a created link is shown once with its share address, and the label clears"],
      "field refusal": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > a bad use count keeps Create off, and a field refusal sits on its field"],
      "revoke confirm": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > revoking asks first and says what changes; Cancel sends nothing, Revoke link sends once"],
      "revoked or used up": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > a used-up or revoked link shows its state and no Revoke button; the list can be empty"],
      "double submit": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > creating is guarded while in flight"],
    } },
    "features/staff/membershipLifecycle/MemberLifecycleDetails.tsx": { flow: "One member's record and titles", states: {
      "record refused": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a saved record is sent once and a refused one shows the sentence with the notes kept"],
      "masked record": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a record whose personal details are masked cannot be saved"],
      "titles": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a title can be added from the free ones and removed; an assigned title is not offered again"],
      "title refused": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a refused title change shows the server's sentence"],
    } },
    "features/staff/membershipLifecycle/MemberRegisterList.tsx": { flow: "The member register and its bulk actions", states: {
      "bulk action results": ["features/staff/membershipLifecycle/MemberRegisterList.test.tsx > applies a bulk action and shows a result for every member"],
      "apply to all matches": ["features/staff/membershipLifecycle/MemberRegisterList.test.tsx > applies one action to every match by filter, after a count confirmation"],
      "switch off": ["features/staff/membershipLifecycle/MemberRegisterList.test.tsx > hides bulk selection without the switch"],
    } },
    "features/staff/membershipLifecycle/MonthlySummaryToggle.tsx": { flow: "Monthly membership summary email", states: {
      "Space Manager switches it": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > the Space Manager switches it off; a person may opt out only while it is on"],
      "another manager": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > another manager only reads the state and can still opt out"],
      "refused": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > a refused change shows in an alert"],
    } },
    "features/staff/membershipLifecycle/RegisterBulkBar.tsx": { flow: "Bulk actions on the register", states: {
      "ability gating, applied once": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > nothing shows without any ability; a chosen action applies to the ticked members once"],
      "more than 200": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > more than 200 chosen members is refused in words before anything is sent"],
      "all matches confirm": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > applying to every match asks first and says how many it covers"],
      "refused, in flight": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > a refused bulk action shows the sentence and an action in flight is guarded"],
    } },
    "features/staff/membershipLifecycle/RenewalDesk.tsx": { flow: "The renewal desk", states: {
      "reminder": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a reminder goes to the ticked members once; a member reminded today cannot be ticked"],
      "extend refused": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > extending needs days and a reason, and a refusal shows in the dialog with both kept"],
      "extend in flight": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > an extension in flight is guarded"],
      "approve renewal": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a renewal waiting for approval offers Approve; a refusal shows the sentence"],
      "empty": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > an empty worklist says nobody is due"],
    } },
    "features/staff/membershipLifecycle/RequestChangesDialog.tsx": { flow: "Send an application back for changes", states: {
      "sent": ["features/staff/membershipLifecycle/RequestChangesDialog.test.tsx > sends the note to the request-changes route and refreshes the queue"],
      "refused": ["features/staff/membershipLifecycle/RequestChangesDialog.test.tsx > explains a typed refusal in words"],
      "availability": ["features/staff/membershipLifecycle/RequestChangesDialog.test.tsx > is absent when the switch is off, after one round, and for invitations"],
      "waiting": ["features/staff/membershipLifecycle/RequestChangesDialog.test.tsx > shows the waiting state and the note once sent back"],
    } },
    "features/staff/membershipLifecycle/TitlesManager.tsx": { flow: "Member titles", states: {
      "new title": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a new title needs a name, is sent once, and the colour reads in words"],
      "refused": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > a refused title shows the sentence and archiving is guarded while it saves"],
      "archive in flight": ["features/staff/membershipLifecycle/__conditions__/LifecycleEdits.conditions.test.tsx > archiving a title in flight is sent once"],
    } },
    "features/staff/membershipLifecycle/joinRegisterSettings.tsx": { flow: "Joining and register switches", states: {
      "switch on": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > turning a switch on keeps the others and is guarded while it saves"],
      "switch off, refused": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > turning one off removes only that key, and a refusal shows the sentence"],
      "warning": ["features/staff/membershipLifecycle/__conditions__/JoiningEdits.conditions.test.tsx > bulk actions without the register switch carry a plain warning"],
    } },
    "features/staff/notificationDestinations/DestinationForm.tsx": { flow: "Add or change an alert room", states: {
      "created, secret once": ["features/staff/notificationDestinations/SigningSecret.test.tsx > shows the generated secret once after creating a room, then never again"],
      "typed secret closes": ["features/staff/notificationDestinations/SigningSecret.test.tsx > closes straight away when the server generated nothing (a typed secret or another channel)"],
    } },
    "features/staff/notificationDestinations/RotateSigningSecret.tsx": { flow: "Rotate a webhook signing secret", states: {
      "grace hours invalid": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > hours outside 0 to 168 are refused on the field and nothing is sent"],
      "refused, in flight": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > a refusal shows the sentence and rotation is guarded while in flight"],
      "rotated, shown once": ["features/staff/notificationDestinations/SigningSecret.test.tsx > rotates with a grace period and reveals the new secret once"],
    } },
    "features/staff/organizationHoursApi.ts": { flow: "An organization's hours bank", states: {
      "saved": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > saving the allowance and adding a grant send their bodies and refresh the bank and the ledger together"],
      "refused": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > a refused adjustment exposes the server's sentence and refreshes nothing"],
    } },
    "features/staff/organizationsApi.ts": { flow: "Organization details and invitations", states: {
      "rename": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > renaming an organization refreshes the lists, its detail and its public page under the old and the new address"],
      "rename refused": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > a refused rename exposes the sentence and refreshes nothing"],
      "invitations": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > creating and revoking an invitation each refresh only that organization's invitations"],
    } },
    "features/staff/panels/AccountabilityPanel.tsx": { flow: "Restrict or restore a member", states: {
      "restrict needs a reason": ["features/staff/panels/AccountabilityPanel.test.tsx > retains anonymous incidents and requires a reason before restriction"],
    } },
    "features/staff/panels/MemberMachineTypes.tsx": { flow: "A Machine Manager's machine-type and single-machine scope", states: {
      "Machine Manager: replace types, All shortcut, authority refresh": ["features/staff/panels/fixedRoles.test.tsx > replaces types only, supports All, and refreshes authority on save"],
      "not a scoped role: honest non-applicable state": ["features/staff/panels/fixedRoles.test.tsx > shows an honest non-applicable state without a save button"],
      "409 (role changed meanwhile): stays visible, not closed as saved": ["features/staff/panels/fixedRoles.test.tsx > keeps a 409 visible across scope refetch and does not close as if saved"],
    } },
    "features/staff/panels/MemberRolesControl.tsx": { flow: "A member's role set from the roster", states: {
      "combine roles; exclusive role replaces the set": ["features/staff/panels/fixedRoles.test.tsx > combines staff roles and replaces the set when either exclusive role is checked"],
      "actor's ceiling (Space Manager restricted)": ["features/staff/panels/fixedRoles.test.tsx > only offers roles within the actor's ceiling, including the Space Manager restriction"],
      "first Machine Manager grant prompts for types": ["features/staff/panels/fixedRoles.test.tsx > posts the complete set and prompts for types after first assigning Machine Manager"],
    } },
    "features/staff/panels/Users.tsx": { flow: "Staff actions for the selected space", states: {
      "scoped to the space": ["features/staff/panels/Users.test.tsx > scopes staff actions to the selected makerspace"],
      "roles tab": ["features/staff/panels/Users.test.tsx > shows the read-only Roles tab only with role authority and falls back to Staff"],
    } },
    "features/staff/panels/staffCards/StaffCardActions.tsx": { flow: "Staff card: download, reissue, revoke, desk print", states: {
      "valid card": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a valid card offers download, reissue and revoke; desk print only while the desk is on"],
      "desk print": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > desk print is offered when the desk is on"],
      "revoked card": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a revoked card offers nothing"],
      "no card": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a holder with no card offers nothing"],
      "revoke and invalidation": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > revoke asks for a reason first, says it stops at once, then sends that reason and reloads the cards"],
      "refused revoke": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a refused revoke keeps the dialog open and shows the server's sentence in an alert"],
      "double submit": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a second click on Revoke card while the first is in flight sends one request"],
      "reissue": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > reissue confirms first, says the old card stops working, then sends one POST"],
    } },
    "features/staff/panels/staffCards/api.ts": { flow: "Staff cards: issue, reissue, revoke, numbering", states: {
      "writes refresh the family": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > issue, bulk issue, reissue and revoke each refresh the whole staff-card family and send the right body"],
      "revoke body and refusal": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > a revoke with no reason sends an empty body, and a refused revoke refreshes nothing"],
      "numbering settings": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > saving the numbering settings replaces the cached settings with the saved ones, and a refusal keeps the old"],
    } },
    "features/staff/panels/staffRoles/StaffBulkInviteDialog.tsx": { flow: "Invite several staff at once", states: {
      "sent per row": ["features/staff/panels/staffRoles/StaffBulkInviteDialog.test.tsx > sends each row with its own or the default roles"],
      "failing row named": ["features/staff/panels/staffRoles/StaffBulkInviteDialog.test.tsx > names the failing row on a 409 and invites nobody"],
    } },
    "features/staff/panels/staffRoles/StaffMfaResetDialog.tsx": { flow: "Reset a staff member's authenticator", states: {
      "allowed: reason required": ["features/staff/panels/staffRoles/StaffRolesPanel.test.tsx > offers Reset authenticator only when the row allows it, and requires a reason"],
    } },
    "features/staff/panels/staffRoles/StaffRoleEditor.tsx": { flow: "Change a person's staff roles and machine scope", states: {
      "active: remove a role (consequence shown, saved, list reloaded)": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > says which roles a removal ends before saving, then saves and reloads the list"],
      "400 field error on the role picker, input kept": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > puts a 400 on the role picker and keeps the chosen roles"],
      "double submit": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > guards a double submit while the change is in flight"],
      "escalation refused (Space Manager is superadmin-only)": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > explains an escalation refusal (Space Manager is superadmin-only) in plain words"],
      "recent sign-in required": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > asks for a recent sign-in when the server needs one, never a raw code"],
      "version conflict": { na: "Staff-role rows carry no version; the server re-checks authority and state on every write." },
    } },
    "features/staff/panels/staffRoles/StaffRoleGrantDialog.tsx": { flow: "Grant staff roles to a member or invite by email", states: {
      "member of this space": ["features/staff/panels/staffRoles/StaffRolesPanel.test.tsx > grants roles to a community member of this space by user id"],
      "invite by email": ["features/staff/panels/staffRoles/StaffRolesPanel.test.tsx > invites by email and reports delivery without any link"],
      "email invitations off": ["features/staff/panels/staffRoles/StaffRolesPanel.test.tsx > hides email invitations when the policy has them off"],
      "restricted member refused (FLOW-STAFF): sentence in the dialog, choice kept": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > a restricted member cannot be granted a role: the server's sentence shows in the dialog, with no raw list or code"],
    } },
    "features/staff/panels/staffRoles/StaffRoleInvitations.tsx": { flow: "Resend or revoke a staff invitation", states: {
      "waiting: revoke confirms first": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > confirms first, then revokes with a translated notice"],
      "waiting: resend reports delivery": ["features/staff/panels/staffRoles/StaffRolesPanel.test.tsx > lists invitations without links and resends with delivery copy"],
      "invitations switched off": ["features/staff/panels/staffRoles/StaffRolesPanel.test.tsx > treats the invitations feature being off as an info state, not a crash"],
      "accepted or revoked": { na: "An accepted, revoked or expired invitation shows its state and offers no control (open-only render)." },
    } },
    "features/staff/panels/staffRoles/StaffRolesPanel.tsx": { flow: "Revoke and restore staff roles", states: {
      "active: revoke with a reason": ["features/staff/panels/staffRoles/StaffRolesPanel.test.tsx > revokes through the revoke route with the optional reason"],
      "active: last Space Manager refused, dialog and reason kept": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > revoke blocked as the last Space Manager keeps the dialog and the typed reason", "features/staff/panels/staffRoles/StaffRolesPanel.test.tsx > shows the mapped copy for a last_manager refusal"],
      "revoked: restore only": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > revoked row: offers Restore only, and restores with a translated notice"],
      "own row: read-only with the reason": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > own row: no controls, and the row says why"],
      "Space Manager row seen by a Space Manager: read-only with the reason": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > a Space Manager's row seen by a Space Manager: read-only, with the superadmin-only reason"],
      "scoped role with no machines": ["features/staff/panels/staffRoles/__conditions__/StaffRolesEdit.conditions.test.tsx > a scoped role with no machines is flagged on the row"],
      "version conflict": { na: "Staff-role rows carry no version; the server re-checks authority and state on every write." },
    } },
    "features/staff/settingsAuthorityApi.ts": { flow: "Who may change which settings", states: {
      "grant changed": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > changing a grant stores the answer and refreshes authority, domain settings and public stats"],
      "lock changed, refused": ["features/staff/__conditions__/StaffHooksEdits.conditions.test.tsx > a lock change refreshes what is editable; a refused one exposes the sentence"],
    } },
    "features/staff/technicians/TechnicianDefaults.tsx": { flow: "Pre-ticked technicians", states: {
      "added": ["features/staff/technicians/TechnicianDefaults.test.tsx > adds a default narrowed to a machine type the technician covers"],
      "removed, no form": ["features/staff/technicians/TechnicianDefaults.test.tsx > removes a default with remove=true, and offers no form without a managed area"],
      "area manager": ["features/staff/technicians/TechnicianDefaults.test.tsx > lets an area manager remove its own default"],
    } },
    "features/staff/technicians/techniciansApi.ts": { flow: "A technician: create, edit, consent, archive", states: {
      "create": ["features/staff/technicians/TechnicianForm.test.tsx > requires a name, then posts the form with email forced into the channels and chosen coverage"],
      "save failure": ["features/staff/technicians/TechnicianForm.test.tsx > shows the save failure in an alert and stays open"],
      "edit by id": ["features/staff/technicians/TechnicianForm.test.tsx > loads their values, hides the who-picker, marks channels needing opt-in and patches by id"],
      "consent": ["features/staff/technicians/TechnicianForm.test.tsx > sends an opt-in link and shows the link, the Telegram start text and the emailed note", "features/staff/technicians/TechnicianForm.test.tsx > withdraws consent only for channels they consented to"],
      "archive": ["features/staff/technicians/TechnicianForm.test.tsx > asks first, says what happens, and archives once"],
    } },
};
