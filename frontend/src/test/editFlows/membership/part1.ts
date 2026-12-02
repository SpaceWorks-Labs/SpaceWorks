import type { AreaRegistry } from "../types";

/** UI-EDIT-B edit flows for membership (decisions 1121-1123), part 1. Each entry is a flow with its states, or a pending gap. */
export const flows: AreaRegistry["flows"] = {
    "features/forms/MemberQuizzes.tsx": { flow: "A member takes a test", states: {
      "open test, submit": ["features/forms/quiz.test.tsx > takes a test and submits only the visible answers, then shows the allowed result"],
      "test edited meanwhile": ["features/forms/__conditions__/QuizChanged.conditions.test.tsx > sends the revision it read, then reloads the new questions, clears answers and says no attempt was used"],
      "attempts used up": ["features/forms/quiz.test.tsx > locks the form once every attempt is used"],
      "passed": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > a passed test says so and offers no form"],
      "switched off or empty": ["features/forms/quiz.test.tsx > renders nothing when the switch is off or there is no test"],
      "refused": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > a refused submission shows the sentence and the chosen answer stays"],
      "double submit": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > a submission in flight is guarded"],
    } },
    "features/forms/QuizAttempts.tsx": { flow: "Review and grade an attempt", states: {
      "open answer graded": ["features/forms/quiz.test.tsx > grades an open answer"],
      "grade refused": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > a refused grade shows the sentence, keeps the typed points and leaves the attempt open"],
      "double submit": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > Save grades is guarded while the grade is being sent"],
    } },
    "features/forms/QuizBuilder.tsx": { flow: "Build, preview and save a test", states: {
      "saved": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > a change is saved once, the lists are refreshed and the builder closes with the saved id"],
      "refused": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > a refused save shows the sentence and keeps the typed title"],
      "double submit; title required": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > a save in flight is guarded and a title is required"],
      "preview refused": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > a refused preview names the problem and shows no member view"],
    } },
    "features/forms/QuizDesk.tsx": { flow: "Archive or restore a test", states: {
      "archived": ["features/forms/quiz.test.tsx > lists tests and archives one"],
      "refused": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > a refused archive shows the server's sentence and the test stays listed"],
      "restore; empty list": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > an archived test offers Restore (a DELETE of the archive) and the archived tab names an empty list"],
      "double submit": ["features/forms/__conditions__/QuizEdits.conditions.test.tsx > an archive in flight disables the buttons so it is sent once"],
    } },
    "features/organizations/OrganizationInvitationRedeemPage.tsx": { flow: "Redeem an organization invitation", states: {
      "signed out: sign in then redeem": ["features/organizations/OrganizationInvitationRedeemPage.signIn.test.tsx > signs a signed-out visitor in with the shared panel, then redeems once", "features/organizations/OrganizationInvitationRedeemPage.signIn.test.tsx > continues to the two-step sign-in step instead of doing nothing"],
      "server failure: Retry": ["features/organizations/OrganizationInvitationRedeemPage.retry.test.tsx > offers Retry for a server-side failure and redeems on the second attempt"],
      "used, expired or revoked": ["features/organizations/OrganizationInvitationRedeemPage.retry.test.tsx > gives a %s refusal the way out, not Retry"],
    } },
    "features/organizations/idProgrammes/JoinPage.tsx": { flow: "Ask to join an ID programme", states: {
      "outage": ["features/organizations/idProgrammes/JoinPage.retry.test.tsx > offers Retry for an outage and reads the programme again when pressed", "features/organizations/idProgrammes/JoinPage.retry.test.tsx > offers Retry after a rate limit"],
      "refusal 403": ["features/organizations/idProgrammes/JoinPage.retry.test.tsx > explains a 403 refusal with the Home way out and no Retry"],
      "required answer": ["features/organizations/__conditions__/OrganizationEdits.conditions.test.tsx > a required answer keeps Ask to join off until it is filled"],
      "request refused": ["features/organizations/__conditions__/OrganizationEdits.conditions.test.tsx > a refused request shows the server's sentence and keeps the typed answer"],
      "double submit": ["features/organizations/__conditions__/OrganizationEdits.conditions.test.tsx > a request in flight is guarded, and a sent one reads the programme again"],
      "waiting or decided": ["features/organizations/__conditions__/OrganizationEdits.conditions.test.tsx > a waiting, approved or closed state shows its own sentence and no form"],
    } },
    "features/organizations/idProgrammes/api.ts": { flow: "ID programmes: lifecycle, cards, imports and approval", states: {
      "delete or archive": ["features/organizations/idProgrammes/ProgrammeLifecycle.test.tsx > deletes a programme that never approved a card and goes back to the list", "features/organizations/idProgrammes/ProgrammeLifecycle.test.tsx > archives a programme with issued cards instead"],
      "create refused": ["features/organizations/idProgrammes/ProgrammesTab.test.tsx > lists the presets and shows the server's typed error"],
      "add card refused": ["features/organizations/idProgrammes/ProgrammeMembers.test.tsx > shows the server's typed error and keeps the typed values"],
      "decide: reject needs a reason": ["features/organizations/idProgrammes/ProgrammeMembers.test.tsx > reject needs a reason of at least 3 characters, then sends it trimmed"],
      "delete request confirmed": ["features/organizations/idProgrammes/ProgrammeMembers.test.tsx > deletes a never-issued request only after confirmation", "features/organizations/idProgrammes/ProgrammeMembers.test.tsx > cancelling the delete confirmation sends nothing"],
      "settings refused, in flight": ["features/organizations/idProgrammes/ProgrammeSettings.test.tsx > shows the server's typed error, keeps the edits, and no Saved message", "features/organizations/idProgrammes/ProgrammeSettings.test.tsx > shows Saving\u2026 and disables the button while the request is in flight"],
    } },
    "features/organizations/organizationSelfServiceApi.ts": { flow: "Create, delete and change members of an organization", states: {
      "created": ["features/organizations/__conditions__/OrganizationEdits.conditions.test.tsx > creating an organization sends the name and slug, then refreshes the staff session and every organization read"],
      "creation refused": ["features/organizations/__conditions__/OrganizationEdits.conditions.test.tsx > a refused creation leaves everything as it was and exposes the error"],
      "deleted, member changed, refused": ["features/organizations/__conditions__/OrganizationEdits.conditions.test.tsx > deleting an organization and changing a member each refresh authority, and a refused member change does not"],
    } },
    "features/organizations/review/reviewApi.ts": { flow: "Review an organization application", states: {
      "decline needs a reason": ["features/organizations/review/OrganizationReviewQueue.test.tsx > will not decline without a reason, then sends the decision with it"],
      "approve": ["features/organizations/review/OrganizationReviewQueue.test.tsx > approves without a reason"],
      "approved: only suspension": ["features/organizations/review/OrganizationReviewQueue.test.tsx > offers only suspension for an approved organization"],
      "resubmit": ["features/organizations/review/OrganizationReviewStatus.test.tsx > shows the reviewer's note and resubmits with the applicant's own note"],
      "hooks: body, refresh, refusal": ["features/organizations/__conditions__/OrganizationEdits.conditions.test.tsx > a review decision and a resubmission send their body and refresh; a refusal is exposed to the dialog"],
    } },
    "features/staff/ClosedNoticeSettings.tsx": { flow: "Closed-for-now banner", states: {
      "draft, discard, save": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > Save is off until something changed, Discard restores the saved text, and a save sends the draft"],
      "refused": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > a refused save keeps the draft and shows the reason"],
    } },
    "features/staff/InvitationRequestsSection.tsx": { flow: "Invite or decline an invitation request", states: {
      "ordered, controls on pending": ["features/staff/InvitationRequestsSection.test.tsx > lists the queue with controls only on pending rows"],
      "invite or decline": ["features/staff/InvitationRequestsSection.test.tsx > invites with the chosen role and declines through their endpoints"],
    } },
    "features/staff/MakerspaceArchiveRequestPanel.tsx": { flow: "Request archiving of a space", states: {
      "file a bounded reason": ["features/staff/MakerspaceArchiveRequestPanel.test.tsx > shows the empty state and files a bounded reason"],
      "pending: withdraw": ["features/staff/MakerspaceArchiveRequestPanel.test.tsx > renders a pending request with its withdraw action"],
      "cooldown refusal": ["features/staff/MakerspaceArchiveRequestPanel.test.tsx > translates the archive cooldown error code into readable copy"],
    } },
    "features/staff/MakerspaceBrandingSettings.tsx": { flow: "Space names, logo and banner", states: {
      "registered name": ["features/staff/__conditions__/SpaceSettingsGaps.conditions.test.tsx > an unchanged or empty registered name cannot be saved, a change is sent once, and a refusal shows the sentence"],
      "public display name": ["features/staff/__conditions__/SpaceSettingsGaps.conditions.test.tsx > the public display name may be blank to fall back to the registered name"],
      "banner": ["features/staff/MakerspaceBannerSettings.test.tsx > labels the existing makerspace cover uploader Banner and refreshes the public home and listing caches"],
    } },
    "features/staff/MakerspaceCustomDomainSettings.tsx": { flow: "Your own domain", states: {
      "verify": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a pending domain can be verified; a changed field hides Verify until it is saved"],
      "verify refused, in flight": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a refused verification shows the sentence, and is guarded while it checks"],
      "save refused": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a refused domain save shows the sentence and keeps the typed domain; an unchanged one cannot be saved"],
    } },
    "features/staff/MakerspaceDirectoryVisibility.tsx": { flow: "Hide this space from the platform", states: {
      "settings loading": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > ticking sends the new value once; while the settings load it is disabled"],
      "saved / refused": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > saves the hidden flag, and a refusal shows in an alert"],
    } },
    "features/staff/MakerspaceEmailSettings.tsx": { flow: "Email delivery and recipients", states: {
      "module off or on": ["features/staff/MakerspaceEmailSettings.test.tsx > has no Email sending settings section while the email module is off, and has it (bound to this space) while on"],
      "own endpoint": ["features/staff/MakerspaceEmailSettings.test.tsx > reads the space's own email settings endpoint, sender and recipients, never the platform one"],
      "recipient toggle": ["features/staff/MakerspaceEmailSettings.test.tsx > shows each manager's own receive state and lets it be toggled"],
    } },
    "features/staff/MakerspaceGeneralSettings.tsx": { flow: "Default language and public inventory", states: {
      "language refused": ["features/staff/__conditions__/SpaceSettingsGaps.conditions.test.tsx > a refused language change shows the server's sentence under the control"],
      "in flight": ["features/staff/__conditions__/SpaceSettingsGaps.conditions.test.tsx > a refused public-inventory switch shows the sentence, and the control is off while it saves"],
      "loading": ["features/staff/__conditions__/SpaceSettingsGaps.conditions.test.tsx > while settings are loading no control can be used"],
      "inventory off": ["features/staff/__conditions__/SpaceSettingsGaps.conditions.test.tsx > turning public inventory off sends false and says so"],
    } },
    "features/staff/MakerspaceLocationSettings.tsx": { flow: "Location label and map link", states: {
      "saved": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > an unchanged form cannot be saved; a change sends trimmed values once"],
      "refused": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a refused save shows the server's sentence and keeps the typed link"],
      "in flight; link set": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a save in flight is guarded and a saved link shows Maps link set with its link"],
    } },
    "features/staff/MakerspaceMembershipSettings.tsx": { flow: "Membership policy for a space", states: {
      "saved once": ["features/staff/MakerspaceMembershipSettings.test.tsx > saves the API field, blocks repeat clicks while pending, and refreshes server state"],
      "refused": ["features/staff/MakerspaceMembershipSettings.test.tsx > shows a refused save and keeps the last server value available for retry"],
      "loading": ["features/staff/MakerspaceMembershipSettings.test.tsx > waits for the settings field before offering a policy change", "features/staff/MakerspaceMembershipSettings.test.tsx > disables a loaded policy while the parent settings query is loading"],
    } },
    "features/staff/MakerspaceProfileSettings.tsx": { flow: "Country, zone, hours and holidays", states: {
      "saved": ["features/staff/MakerspaceProfileSettings.test.tsx > loads and saves country, zone, multiple intervals and a holiday; refreshes related server state"],
      "overlap blocked": ["features/staff/MakerspaceProfileSettings.test.tsx > blocks overlapping intervals before sending a mutation"],
      "only edited fields": ["features/staff/MakerspaceProfileSettings.test.tsx > sends only edited fields so a timezone edit cannot overwrite payment currency or hours"],
      "field errors": ["features/staff/MakerspaceProfileSettings.test.tsx > shows typed field errors and retains the editable draft"],
      "discard": ["features/staff/MakerspaceProfileSettings.test.tsx > discards profile fields without sending a mutation"],
    } },
    "features/staff/MakerspacePublicSiteSettings.tsx": { flow: "Publish the public site and choose the homepage shortcut", states: {
      "publication": ["features/staff/MakerspacePublicSiteSettings.test.tsx > updates publication and invalidates every bootstrap including the member portal"],
      "homepage refused": ["features/staff/MakerspacePublicSiteSettings.test.tsx > writes an explicit home choice and surfaces an API failure"],
      "labels in words": ["features/staff/__conditions__/SpaceSettingsGaps.conditions.test.tsx > offers the shortcut choices as words, and a refusal keeps the old choice"],
    } },
    "features/staff/MakerspacePublicStatsSettings.tsx": { flow: "Public borrower names", states: {
      "turned on, refused": ["features/staff/__conditions__/SpaceSettingsGaps.conditions.test.tsx > turning it on is sent once with the control off meanwhile; a refusal shows the sentence"],
      "loading": ["features/staff/__conditions__/SpaceSettingsGaps.conditions.test.tsx > while loading the control cannot be used"],
    } },
    "features/staff/MakerspaceReminderSettings.tsx": { flow: "Event and booking reminder hours", states: {
      "saved": ["features/staff/MakerspaceReminderSettings.test.tsx > saves lead hours and refreshes makerspace server state"],
      "blank disables": ["features/staff/MakerspaceReminderSettings.test.tsx > allows an empty booking policy to disable reminders"],
      "duplicates refused": ["features/staff/MakerspaceReminderSettings.test.tsx > rejects duplicate offsets without submitting"],
      "module off": ["features/staff/MakerspaceReminderSettings.test.tsx > hides settings for disabled modules"],
    } },
    "features/staff/MakerspaceSubdomainSettings.tsx": { flow: "Request a platform subdomain", states: {
      "not hosted": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a space not hosted by the platform shows nothing"],
      "pending": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a request already waiting turns the form off and says so, and its status reads in words"],
      "refused": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a refused request shows the sentence and keeps the typed label"],
      "double submit": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a request in flight is sent once"],
    } },
    "features/staff/MakerspaceWebhookSettings.tsx": { flow: "Chat webhooks", states: {
      "module off / configured": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a channel whose module is off shows no card; the others show Configured or Not configured"],
      "save refused": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > a refused save shows the sentence on the card and keeps the pasted URL out of the page text"],
      "clear confirm": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > clearing a saved webhook asks first and names the consequence; Cancel sends nothing"],
      "nothing saved": ["features/staff/__conditions__/SpaceChannelSettingsGaps.conditions.test.tsx > nothing can be cleared while no webhook is saved"],
    } },
    "features/staff/MemberClaimCodes.tsx": { flow: "Claim codes for walk-in members", states: {
      "issue": ["features/staff/MemberClaimCodes.test.tsx > offers only walk-ins and renders the one-time code, QR, and expiry"],
      "revoke": ["features/staff/MemberClaimCodes.test.tsx > revokes an active code and clears the displayed secret"],
      "load error": ["features/staff/MemberClaimCodes.test.tsx > shows load errors without claiming the list is empty"],
    } },
    "features/staff/MemberTermsDialog.tsx": { flow: "Start or cancel a member's term", states: {
      "active term: cancel confirms first; expired term shown as a word": ["features/staff/MembershipPlansSection.test.tsx > shows the member's terms, starts a new one on the chosen plan and cancels the active one"],
    } },
    "features/staff/MembersPanel.tsx": { flow: "Approve, decline, invite and revoke members", states: {
      "approve": ["features/staff/MembersPanel.test.tsx > approves with the role the dropdown shows, without the dropdown being touched", "features/staff/MembersPanel.test.tsx > sends an optional plan with approval"],
      "invite": ["features/staff/MembersPanel.test.tsx > invites with the shown role, and posts a changed one"],
      "cancel invitation": ["features/staff/MembersPanel.test.tsx > lists invitations with the module off and lets staff cancel one"],
      "decline or revoke confirm": ["features/staff/MembersPanel.test.tsx > posts decline and revoke reasons only after confirmation"],
    } },
    "features/staff/MembershipAdmissionReview.tsx": { flow: "Review a membership application", states: {
      "hold": ["features/staff/MembershipAdmissionReview.hold.test.tsx > puts an application on hold with a note and an optional date", "features/staff/MembershipAdmissionReview.hold.test.tsx > a held application shows its note and resumes"],
      "switch off": ["features/staff/MembershipAdmissionReview.hold.test.tsx > offers no hold button while the switch is off"],
      "rounds of changes": ["features/staff/MembershipAdmissionReview.hold.test.tsx > allows asking for changes until the third round has been used", "features/staff/MembershipAdmissionReview.hold.test.tsx > stops offering changes after three rounds"],
      "repeat approval blocked": ["features/staff/MembershipAdmissionReview.test.tsx > shows the answer snapshot and named vouchers while preventing repeat approval"],
    } },
    "features/staff/MembershipAdmissionSettings.tsx": { flow: "Admission recipe", states: {
      "edit and save": ["features/staff/MembershipAdmissionSettings.test.tsx > lets a manager edit a recipe before saving and refreshes member state"],
    } },
    "features/staff/MembershipPlansSection.tsx": { flow: "Create, edit, activate and archive membership plans", states: {
      "new plan": ["features/staff/MembershipPlansSection.test.tsx > lists plans with their interval and price and creates a new one"],
      "existing plan: edit and toggle activity": ["features/staff/MembershipPlansSection.test.tsx > edits an existing plan through PATCH and toggles activity"],
      "invalid input": ["features/staff/MembershipPlansSection.test.tsx > validates like the serializer"],
    } },
    "features/staff/MembershipWaiverPanel.tsx": { flow: "Publish or deactivate the membership waiver", states: {
      "active waiver: publish a new version, deactivate after a confirm": ["features/staff/MembershipWaiverPanel.test.tsx > loads the current waiver, publishes a new version and deactivates it"],
      "no waiver": ["features/staff/MembershipWaiverPanel.test.tsx > explains when no waiver is active"],
      "load failure": ["features/staff/MembershipWaiverPanel.test.tsx > shows loading and errors"],
    } },
    "features/staff/NotificationChannelPreferences.tsx": { flow: "Notification channels per feature", states: {
      "saved tick": ["features/staff/devicesNotificationMatrix.test.tsx > renders devices default-off and saves an explicit opt-in"],
      "refused: tick put back": ["features/staff/__conditions__/NotificationChannelPrefs.conditions.test.tsx > a refused tick is put back in the saved state and the server's sentence is shown"],
      "in flight": ["features/staff/__conditions__/NotificationChannelPrefs.conditions.test.tsx > while a tick is saving every tick is off so it is sent once, and the tick shows as on straight away"],
      "setup warning": ["features/staff/__conditions__/NotificationChannelPrefs.conditions.test.tsx > a channel switched on without its webhook gets a setup warning in words, and a saved tick refreshes the matrix"],
    } },
    "features/staff/NotificationDestinations.tsx": { flow: "Alert rooms", states: {
      "delete refused": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > a room can be deleted; a refused delete shows the sentence and the list is read again"],
      "no chat app": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > with no chat app switched on, Add a room is off and says why; with one it opens the form"],
      "secret shown once": ["features/staff/notificationDestinations/SigningSecret.test.tsx > shows the generated secret once after creating a room, then never again"],
    } },
    "features/staff/NotificationMuteMatrix.tsx": { flow: "Mute an email recipient for an event", states: {
      "tick saved, in flight": ["features/staff/__conditions__/NotificationMuteMatrix.conditions.test.tsx > a tick shows as muted straight away, every tick is off while it saves, and it is sent once"],
      "refused: put back": ["features/staff/__conditions__/NotificationMuteMatrix.conditions.test.tsx > a refused mute is put back and the server's sentence is shown"],
      "email channel off: read-only": ["features/staff/__conditions__/NotificationMuteMatrix.conditions.test.tsx > while a feature's Email channel is off its mutes are read-only and say why"],
    } },
    "features/staff/NotificationRecipientEvent.tsx": { flow: "Who is notified for one event", states: {
      "no rule, space-wide": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > no rule for a space-wide manager says everyone whose role covers the area is notified"],
      "no rule, delegated": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > no rule for a delegated manager says nothing is selected in their partition"],
      "other policy hidden": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > another policy's hidden recipients are acknowledged without naming an author"],
      "staff-only family": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a printing rule offers staff kinds only, never All members or the person it is about"],
      "delegated needs scope": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a delegated rule with no machine scope is an alert and Save stays disabled"],
      "save and invalidation": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > saving sends the whole rule set for this event once and reloads the rules"],
      "refused": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a refused save is an alert with the server's sentence and keeps the edited rules"],
      "double submit": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a second click on Save while the first is in flight sends one request"],
    } },
    "features/staff/NotificationTimingSettings.tsx": { flow: "Quiet hours and digest time", states: {
      "refused": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > a refused save shows the server's sentence and keeps the edit"],
      "double submit": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > saving is guarded while in flight, then says it saved"],
    } },
    "features/staff/OrganizationEmailSender.tsx": { flow: "Co-host email sender", states: {
      "refused": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > an organization's sender saves once and says so; a refusal shows the sentence and keeps the typed name"],
    } },
    "features/staff/PiiAccessBanner.tsx": { flow: "Open or close platform access to personal data", states: {
      "open needs a reason": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > a superadmin needs a reason of ten characters before the window opens, and a refusal shows the sentence"],
      "close": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > an open window offers Close now, which is sent once"],
      "read-only for managers": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > a space manager sees the windows read-only, with no open or close control"],
    } },
    "features/staff/SpaceEmailSender.tsx": { flow: "Own mail server test and sender details", states: {
      "test in flight": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > the space's test email names each result in words, and is guarded while it sends"],
      "test refused": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > a refused test reads as its plain sentence, never the code"],
      "sender refused": ["features/staff/__conditions__/NotificationEmailEdits.conditions.test.tsx > the sender form appears only with its switch, and a refusal keeps the typed name"],
    } },
    "features/staff/WalkInMemberForm.tsx": { flow: "Create a walk-in member", states: {
      "field errors": ["features/staff/WalkInMemberForm.test.tsx > shows a refused submit under each field and focuses the summary that links to them (UX-PRO S1)"],
      "selection after refresh": ["features/staff/WalkInMemberForm.test.tsx > selects an active walk-in only after the borrower list refreshes"],
      "awaiting payment": ["features/staff/WalkInMemberForm.test.tsx > keeps an awaiting-payment applicant out of the handout selection"],
      "vouch answers": ["features/staff/WalkInMemberForm.test.tsx > validates and sends staff-collected application answers for a vouch applicant"],
      "closed mode": ["features/staff/WalkInMemberForm.test.tsx > refuses creation in closed mode", "features/staff/WalkInMemberForm.test.tsx > keeps creation disabled when admission conditions could not be loaded"],
    } },
    "features/staff/WebsiteEmbedOrigins.tsx": { flow: "Website embed origins", states: {
      "saved": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > loads, saves the trimmed non-empty lines, and says it saved"],
      "refused": ["features/staff/__conditions__/SpaceSettingsToggles.conditions.test.tsx > a server refusal keeps the typed text and shows the reason; a failed load disables the form"],
    } },
    "features/staff/groupings/GroupingsSettings.tsx": { flow: "Archive a grouping value", states: {
      "archive confirmed": ["features/staff/groupings/groupingsConfirm.test.tsx > archiving a value is confirmed with what stops matching, then sent once"],
    } },
    "features/staff/groupings/GroupingsSwitches.tsx": { flow: "Switch member groupings on or off", states: {
      "on at once, off asks": ["features/staff/groupings/groupingsConfirm.test.tsx > switching groupings on saves at once, switching off asks first and names the effect on scoped staff"],
      "cancel": ["features/staff/groupings/groupingsConfirm.test.tsx > Cancel leaves the switch on and sends nothing"],
      "refused": ["features/staff/groupings/groupingsConfirm.test.tsx > shows a refused switch-off inside the dialog"],
    } },
    "features/staff/groupings/MemberGroupingsField.tsx": { flow: "A member's grouping values", states: {
      "one dimension edited": ["features/staff/groupings/groupingFields.test.tsx > edits one dimension and sends only what changed"],
      "held or refused": ["features/staff/groupings/groupingFields.test.tsx > lists what the member holds and nothing when empty or refused"],
      "server refuses": ["features/staff/groupings/groupingFields.test.tsx > renders nothing when the server refuses"],
    } },
    "features/staff/groupings/SmartGroupsPanel.tsx": { flow: "Smart groups: build, preview and archive", states: {
      "empty": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > no groups yet shows the empty explanation and the builder"],
      "saved group": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a saved group offers Preview and Archive; Preview counts the matching members"],
      "archive and invalidation": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > archiving sends one POST and reloads the smart group list"],
      "in use by a plan": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a group a plan still renews by cannot be archived and the refusal says which step comes next"],
      "list failed": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a failed list load is an alert"],
      "incomplete builder": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > Save stays disabled until the name and every condition are complete"],
      "refused save": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a refused save shows the server's sentence in an alert and keeps the form"],
      "double submit": ["features/staff/__conditions__/PlatformMembershipGaps.conditions.test.tsx > a second click on Save while the first is in flight sends one request"],
      "row to condition": ["features/staff/groupings/groupings.test.tsx > is null while the row is incomplete"],
    } },
};
