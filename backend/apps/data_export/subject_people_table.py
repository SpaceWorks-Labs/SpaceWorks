"""Every link to a person that their own export does not follow, and why (decision 2256).

One line per model, ``app.Model:column,column``. ``subject_left_out.problems()`` compares it with the installed
models link by link, so a new model, a second person column or a new model behind somebody's row stops the
build until it is exported, given a role, or listed here with a reason that is true for each of its columns. The
person reads the reasons in the file.
"""

from django.utils.translation import gettext_noop

STAFF_WORK = gettext_noop("Records of work done for the space. They show who created, approved or handled something.")
SPACE_SIDE = gettext_noop("Decisions, corrections, stock and money entries that staff made about one of your records. "
                          "They exist and can hold staff notes. The space's privacy contact handles requests for them.")
JUDGING = gettext_noop("Work as a judge or mentor. It is about the teams, so a copy would show them.")
PROJECT_SCORES = gettext_noop("Scores, notes and feedback that judges wrote about projects, yours included if you were on a "
                              "team. They exist and are left out, because they are the judges' work and about whole teams. "
                              "Feedback released to your team is on its event page.")
PROJECT_REASONS = gettext_noop("A note by judges or the event team on why a project got an award or was hidden from the gallery. "
                               "If it is about your project, the space's privacy contact handles requests for it.")
SYSTEM = gettext_noop("Working steps of the system, such as queues, locks, print jobs and upload checks. "
                      "They hold no information about you that is missing from this file.")
PAGES = gettext_noop("Old versions of public pages on which your profile was shown.")
SECURITY = gettext_noop("Codes, keys, sessions and other sign-in records. Copying them could let someone act as you.")
SIGN_IN_LOG = gettext_noop("Times, addresses and browsers of sign-in attempts. They are filed under the user name that was "
                           "typed, so another person's attempt can be among them. The space's privacy contact handles "
                           "requests for them.")
DEVICE_ADDRESS = gettext_noop("Technical addresses of your phone or browser, or private calendar links.")
ACCOUNT = gettext_noop("Belongs to your account, not to this space. It is in the account profile part of this file, "
                       "or in the saved details you can download from your account page.")
SHARED = gettext_noop("Shared by several people, so a copy would also show the others. Your own part is in this file.")
OTHER_PEOPLE = gettext_noop("It names another person.")
NOT_MATCHED = gettext_noop("Filed under an e-mail address, not under your account, so it cannot be matched to you for "
                           "certain. Ask the space.")
BUSINESS = gettext_noop("Contact details of a business or of the space itself.")
PLATFORM = gettext_noop("Internal records of the platform. They hold an account number and nothing else about you.")

_NOT_FOLLOWED = {
    ACCOUNT: """
        accounts.AccountProfilePhoto:user accounts.AccountSavedDetailsExportJob:user accounts.MemberSavedAsset:user
        accounts.MemberSavedDetail:user accounts.SavedDetailCommandReceipt:user accounts.SavedDetailUpdateIntent:user
        makerspaces.AccountProfile:user makerspaces.AccountProject:profile makerspaces.AccountTimelineEntry:profile
        makerspaces.ProfileAchievement:profile makerspaces.ProjectImage:project
        makerspaces.ProjectTeammate:added_by,user""",
    BUSINESS: """
        integrations.PlatformEmailSettings:from_email presence.AnthiasPlayer:username
        makerspaces.Makerspace:anonymous_requester,archived_by,created_by,smtp_from_email
        makerspaces.MembershipPlan:join_phone organizations.Organization:billing_email,contact_email,created_by
        payments.Sponsor:contact_email,contact_name,contact_phone,created_by
        procurement.Vendor:contact_name,created_by,email,phone warranty.Warranty:vendor_contact""",
    DEVICE_ADDRESS: """
        bookings.BookingCalendarFeed:user card_designs.WalletDeviceRegistration:wallet_pass
        events.MemberCalendarFeed:membership events.PersonalCalendarFeed:user
        integrations.PushDevice:device_grant,user maintenance.MaintenanceCalendarFeed:user
        notifications.BrowserAlertSubscription:user notifications.BrowserFirebaseInstallation:user
        notifications.BrowserFirebaseRegistration:user""",
    JUDGING: """
        events.EventResultRound:round events.EventShift:mentor_assignment events.JudgeAssignment:judge_role_assignment
        events.JudgePairwiseComparison:judge events.JudgePairwiseCursor:judge events.JudgeRankingBallot:judge
        events.JudgePairwiseInvalidation:comparison,reason events.JudgeRankingChoice:assignment,ballot
        events.JudgingCriterion:round events.JudgingRound:coverage_exception
        events.JudgingRoundProject:snapshot
        events.JudgingPanelSeat:judge_role_assignment events.JudgingReason:actor events.MentorNomination:mentor
        events.MentorRoundCheckin:mentor events.MentorTeamAssignment:created_by,mentor_assignment
        events.OfficeHoursChange:actor""",
    NOT_MATCHED: """
        hosting_requests.HostingRequest:applicant_email,applicant_phone
        makerspaces.PendingImportedMembership:email tenant_migration.ImportIdentityDecision:source_email
        makerspaces.InvitationRequest:email,handled_by,phone""",
    OTHER_PEOPLE: """
        card_designs.CardHolderExtras:emergency_contact_name,emergency_contact_phone
        makerspaces.GuestPassInvite:email,guest_pass,invited_by,sponsor makerspaces.TeammateBlock:owner,person""",
    PAGES: """
        events.EventPageRevisionMember:profile makerspaces.MakerspacePublicPageRevisionMember:profile
        organizations.OrganizationPublicPageRevisionMember:profile""",
    PLATFORM: """
        accounts.AccountMergeIntent:source,survivor accounts.AccountMergeRecord:source,target
        accounts.AccountPurgeObject:user accounts.AccountPurgeProgress:user accounts.AccountRestoreIntent:user
        backup.DeploymentRecoveryState:acknowledged_by,recovery_principal
        data_export.DataExportJob:download_issued_to,requested_by encryption.PiiAccountWriteFence:user
        encryption.PiiGlobalWriteFence:actor_id encryption.PiiMakerspaceWriteFence:actor_id
        integrations.DocumentEmailIntent:document,email_log,recipient integrations.NotificationIngress:signed_user
        makerspaces.ImportedUserReconciliation:target_user tenant_migration.MigratedOutHandoff:reopened_by
        tenant_migration.ReceiptConsumption:consumed_by""",
    PROJECT_REASONS: "events.EventAward:reason events.GalleryEntry:hidden_reason",
    PROJECT_SCORES: "events.JudgeScore:assignment",
    SECURITY: """
        accounts.AppleRefreshCredential:social_identity accounts.AppleRevocation:user
        accounts.DeviceRefreshFamily:grant,user accounts.DeviceRefreshToken:family
        accounts.EmailVerificationChallenge:email,user
        accounts.MFAChallenge:user accounts.MemberClaimCode:issued_by,membership,revoked_by
        accounts.OidcBrowserAttempt:intended_membership,intended_user accounts.PasswordResetEnvelope:user
        accounts.PhoneVerificationChallenge:phone_e164,user accounts.ReauthenticationSession:user
        accounts.SocialLoginNonce:device_grant accounts.StaffInvitation:accepted_by,account,created_by
        accounts.StaffMfaGrace:user accounts.UserMFA:user accounts.User_groups:user
        accounts.User_user_permissions:user accounts.WebAuthnCeremony:user
        bookings.BookingSpaceStaffGrantInvite:created_by,redeemed_by
        card_designs.CardVerifyToken:event_card,member_card,programme_card,staff_card
        card_designs.WalletPass:event_card,member_card,programme_card,staff_card
        devices.AdapterCredential:created_by,user encryption.AccountPiiKey:user
        events.EventRegistrationCredential:registration,revoked_by events.EventStaffGrantInvite:created_by,redeemed_by
        events.HackathonTeamInvite:created_by,redeemed_by integrations.NotificationEndpointChallenge:endpoint,user
        integrations.NotificationMediaGrant:certificate,delivery,document oauth2_provider.AccessToken:user
        oauth2_provider.Application:user oauth2_provider.DeviceGrant:user oauth2_provider.Grant:user
        oauth2_provider.IDToken:user oauth2_provider.RefreshToken:user
        organizations.OrganizationInvitation:created_by,redeemed_by payments.PaymentPayLink:created_by,payment
        payments.StripeConnectOAuthState:initiated_by
        token_blacklist.BlacklistedToken:token token_blacklist.OutstandingToken:user""",
    SIGN_IN_LOG: """
        axes.AccessAttempt:username axes.AccessAttemptExpiration:access_attempt axes.AccessFailureLog:username
        axes.AccessLog:username""",
    SHARED: """
        events.EventAward:submission_snapshot events.GalleryConsent:snapshot,team events.GalleryConsentItem:asset
        events.GalleryEntry:snapshot events.GalleryEntryAsset:asset events.GalleryEntryLink:entry
        events.HackathonApplicationCohort:team events.HackathonSubmission:current_snapshot,team
        events.HackathonTeam:leader events.JudgingFinalist:snapshot events.PeoplesChoiceStanding:submission_snapshot
        events.SnapshotAsset:asset events.SnapshotLink:snapshot events.SnapshotPrize:snapshot
        events.SnapshotStage:snapshot events.SnapshotTrack:snapshot events.SubmissionLink:submission
        events.SubmissionSnapshot:submitted_by events.SubmissionStageEntry:current_snapshot""",
    SPACE_SIDE: """
        bookings.OrganizationHoursLedger:actor,booking
        card_designs.CardPhotoRequest:event_card,member_card,programme_card,requested_by,staff_card
        event_reimbursements.BudgetEntry:actor,decision
        event_reimbursements.ClaimScreeningReview:claim,reviewer,revision
        event_reimbursements.GrantAwardRevision:actor,award events.AdmissionStageAssignment:application,reviewer
        events.AdmissionStageReview:assignment events.ApplicationReview:assignment
        events.StageShortlistEntry:snapshot events.SubmissionIntegrityCheck:snapshot
        events.AdmissionStageEntry:actor,application,decision events.ApplicationReviewAssignment:application,reviewer
        events.EventAttendanceCorrection:actor,registration events.EventBadgePrint:actor,card,registration
        events.EventCertificateSignatoryApproval:approved_by,signatory events.EventContributionHoursEntry:actor,hours
        events.EventContributorAdmission:actor,assignment,registration
        events.EventGrantEntitlement:created_by,grant,revoked_by,role_assignment,shift_signup,speaker
        events.EventHelpAction:actor,from_assignment,request,to_assignment
        events.EventOrderDue:created_by,order,refund_case,seat events.EventRequirementOverride:actor,assignment
        events.EventShiftAttendanceCorrection:actor,attendance events.HackathonPrizeOutcome:payout,recorded_by,share
        events.MachineEventCostApproval:payment
        machines.MachineConsumableAdjustment:created_by,service_request,usage_entry
        maintenance.IssueEvent:actor,contact,issue maintenance.IssuePhoto:issue,uploaded_by
        maintenance.RepairPart:issue maintenance.RoomOutage:ended_by,issue,started_by
        maintenance.TechnicianDefault:contact maintenance.TechnicianDispatch:contact,issue,sent_by
        payments.EventPayeeReview:actor,obligation,payee_revision
        payments.EventPayoutObligationRevision:actor,obligation payments.LedgerEntry:created_by,receipt,voided_by
        payments.LoanFeeWaiver:created_by,request payments.PaymentCaptureFlag:payment,refund_case,resolved_by
        payments.PaymentDisputeEvent:dispute payments.PayoutEligibility:acknowledged_by,obligation
        payments.PayoutHold:actor,obligation
        payments.SettlementConfirmation:claim,decided_by,payment,proposed_by,settlement
        shop.ShopOrderReturn:created_by,line,order,refund_case shop.ShopStockMovement:actor,order""",
    STAFF_WORK: """
        accounts.IPAccessRule:created_by accounts.NativeAppRegistration:approved_by admin.LogEntry:user
        admin_api.BulkImportJob:actor apiclients.ApiClient:created_by apiclients.OAuthAppRegistration:created_by
        audit.AuditLog:actor audit.AuditVerificationRun:requested_by backup.BackupArchive:requested_by
        backup.BackupDestination:created_by backup.BackupKeyFingerprint:retired_by
        backup.MakerspaceRestoreOperation:confirmed_by,requested_by backup.RestoreOperation:requested_by
        bookings.BookableSpace:created_by bookings.BookableSpacePhoto:uploaded_by bookings.BookingBroadcast:created_by
        bookings.OrganizationHoursAllowance:updated_by boxes.QrCode:created_by card_designs.CardDesign:updated_by
        card_designs.CardDesignApproval:decided_by,requested_by card_designs.CardDesignAsset:uploaded_by
        card_designs.CardDesignRevision:created_by card_designs.CardJob:requested_by
        card_designs.CardPhotoBatch:created_by devices.AdapterBinding:created_by devices.AdapterCommand:created_by
        devices.AdapterConfigVersion:created_by devices.AdapterPose:saved_by devices.AdapterTypeProfile:updated_by
        devices.AdapterWatch:viewer devices.AdapterWebhook:created_by devices.Device:created_by,revoked_by
        devices.DeviceCommand:created_by devices.DeviceEnrollment:created_by,revoked_by
        devices.LabelPrintCommand:requested_by devices.MachineTypeIntegration:created_by
        devices.PrinterDeviceBinding:created_by devices.ShelfCheck:checked_by
        event_reimbursements.ReimbursementProgramme:approved_by,created_by events.AdmissionStage:created_by
        events.AdmissionStageReviewer:added_by,reviewer events.ApplicationDecisionBatch:actor
        events.BadgePrintJob:actor events.CertificateIssueBatch:actor events.Event:created_by
        events.EventAttendanceRound:sent_by events.EventAudienceOrganization:added_by events.EventBroadcast:created_by
        events.EventBroadcastPreview:created_by events.EventCheckInList:created_by
        events.EventCollaborator:invited_by,responded_by events.EventCredentialCommand:actor
        events.EventEmbedPolicy:updated_by events.EventFormRevision:created_by events.EventOrganizer:created_by
        events.EventPageRevision:created_by events.EventParticipationSettings:updated_by
        events.EventResultRevision:created_by events.EventRolePosting:permission_issuer
        events.EventSalesSettings:updated_by events.EventSeries:created_by
        events.EventSeriesCollaborator:invited_by,responded_by events.EventSeriesOrganizer:created_by
        events.EventShortLink:created_by,retired_by events.EventStageForm:created_by events.FinalistAdvance:created_by
        events.FinalistAnnouncement:published_by events.GalleryAmendment:actor events.GalleryPublication:published_by
        events.MentorAlertRoute:created_by events.MentorAssignmentRun:created_by events.MentorImportPreview:actor
        events.PeoplesChoiceResult:published_by events.ResultAnnouncement:published_by
        events.SponsorWinnerProposal:proposed_by events.StageActivationJob:actor events.StageExtension:created_by
        events.StageShortlist:created_by events.StageShortlistAnnouncement:published_by
        events.SubmissionIntegrityFlag:reviewer forms_quiz.FormVersion:created_by forms_quiz.Quiz:created_by
        groupings.SmartGroup:created_by hosting_requests.HostingRequestRevision:actor,request
        id_programmes.IdProgramme:created_by id_programmes.IdProgrammeImport:created_by
        integrations.ChatTemplate:updated_by integrations.EmailNotificationMute:created_by
        integrations.EmailSuppression:created_by integrations.NotificationPreference:updated_by
        integrations.OrganizationEmailSender:updated_by integrations.ReminderRoutingSettings:updated_by
        integrations.ReminderWording:updated_by machines.EventInductionLink:created_by machines.Machine:created_by
        machines.MachineConsumable:created_by machines.MachineConsumablePool:created_by
        machines.MachineDocument:uploaded_by machines.MachineDowntime:ended_by,started_by
        machines.MachineErrorLog:logged_by machines.MachineJobBatch:started_by
        machines.MakerspaceMachineTypePricing:created_by,updated_by machines.PrintingCutoverRepair:resolved_by
        machines.SupervisedSession:closed_by,instructor
        maintenance.IncidentAction:assignee,created_by,done_by,incident
        maintenance.IssueAssignment:contact,issue,person maintenance.MaintenanceLog:performed_by
        maintenance.MaintenanceLogDocument:uploaded_by maintenance.MaintenanceSchedule:created_by
        maintenance.SubjectMaintenanceLog:performed_by maintenance.WorkOrder:assignee,closed_by,created_by
        makerspaces.CommunityPolicy:updated_by makerspaces.GuardianConsentTerms:created_by
        makerspaces.GuestPassPolicy:updated_by makerspaces.MakerspaceArchiveRequest:requested_by,resolved_by
        makerspaces.MakerspacePublicPageRevision:created_by makerspaces.MakerspaceSecurityLock:locked_by
        makerspaces.MakerspaceWaiver:created_by makerspaces.MembershipImportBatch:created_by
        makerspaces.MembershipInviteLink:created_by makerspaces.ModuleSettingLock:locked_by,released_by
        makerspaces.Station:created_by makerspaces.StationOperatorLease:actor
        makerspaces.SubdomainRequest:decided_by,requested_by managed_hosting.HostingInvoice:created_by
        managed_hosting.HostingInvoiceReceipt:recorded_by managed_hosting.HostingPlan:created_by
        managed_hosting.PlatformHostingBillingSettings:updated_by managed_hosting.PlatformLimitDefault:updated_by
        managed_hosting.PlatformThrottleRate:updated_by managed_hosting.SpaceHostingType:updated_by
        managed_hosting.SpacePlanAssignment:assigned_by notifications.MemberBroadcast:created_by
        notifications.SpaceNotice:created_by,removed_by,updated_by operations.InventoryAdjustment:created_by
        operations.QrPrintBatch:created_by operations.ReportExportJob:requested_by
        operations.ReportSchedule:created_by operations.StockTransfer:created_by
        operations.StocktakeLedgerEntry:created_by operations.StocktakeSession:approved_by,started_by
        organizations.OrganizationMakerspace:created_by organizations.OrganizationPublicPageRevision:created_by
        organizations.OrganizationReview:actor payments.DonationCampaign:created_by
        payments.DonationSettings:updated_by payments.EventFinanceBudget:set_by payments.EventMoneySettings:updated_by
        payments.FinanceRetentionPolicyRevision:actor payments.MakerspaceTaxSettings:updated_by
        payments.OpeningBalance:set_by payments.PayoutExportBatch:created_by payments.PriceOverride:updated_by
        payments.PricingDefault:updated_by payments.ReceiptAllocationOverride:actor payments.RefundPolicy:updated_by
        payments.SponsorEventLink:created_by payments.SponsorPerk:fulfilled_by payments.SponsorshipCharge:created_by
        procurement.ToBuyItem:created_by,purchaser procurement.ToBuyReceipt:uploaded_by
        shop.ShopCashSession:closed_by,confirmed_by,opened_by shop.ShopProduct:created_by shop.ShopSettings:updated_by
        space_controls.PlatformAnnouncement:cancelled_by,created_by
        space_controls.SpaceControlState:read_only_by,scheduled_by,suspended_by
        tenant_migration.DisclosureClosureApproval:approved_by,revoked_by
        tenant_migration.MigrationPairing:approved_by tenant_migration.SelfHostMoveRequest:decided_by,requested_by
        tenant_migration.SourceMigrationGate:actor tenant_migration.TenantDumpCapture:requested_by
        tenant_migration.TenantImportJob:actor warranty.WarrantyDocument:uploaded_by""",
    SYSTEM: """
        card_designs.CardPhotoCutout:event_card,member_card,programme_card,requested_by,staff_card
        event_reimbursements.BudgetReservation:award,decision event_reimbursements.ReimbursementWorkItem:award,claim
        events.BadgePrintResource:presentation,registration events.CertificateIssueBatchItem:certificate
        events.EventAnswerDerivation:application,registration,role_assignment events.EventCheckoutHold:order
        events.EventCommandReceipt:actor events.EventContributorNotice:booking,signup
        events.EventMachineBookingLink:booking events.EventPresentationCommand:presentation
        events.MachineEventLink:booking,service_request,session events.MentorNotificationIntent:request
        events.MentorRoundLock:mentor events.SubmissionAssetWork:asset,participant_asset
        evidence.EvidenceUploadFinalization:evidence
        hardware_requests.ReplayCommand:actor,evidence,resolved_by,result_loan,result_request,result_return_event,subject_loan,subject_request
        integrations.EmailProviderWebhookReceipt:log
        integrations.MessagingRecipientCorrelation:probe_delivery,probe_notification_delivery
        operations.CloudEmailReservation:log payments.EventPayoutCommandReceipt:actor,obligation
        payments.PayoutExportBatchItem:obligation,payee_revision shop.ShopCheckoutHold:order""",
}


def by_link(groups):
    """``{(model label, column): group}`` from ``{group: "app.Model:column,column ..."}``."""
    return {(label, column): group for group, text in groups.items()
            for label, columns in (entry.split(":") for entry in text.split()) for column in columns.split(",")}


NOT_FOLLOWED = by_link(_NOT_FOLLOWED)
