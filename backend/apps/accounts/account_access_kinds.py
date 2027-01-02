"""Every kind of thing that lets somebody into an account or act for its person, and what ends it.

One row per model that points at a person (or at their membership) and holds a secret or is named like a way
in, and one per such column of the account itself. ``tests/accounts/test_account_access_kinds.py`` finds the
models by their fields and names and fails for one that has no row here, so a new kind cannot be added without
deciding these questions.

The first word says what "This wasn't me" does with it:

- ``ENDED``: ``credential_revocation`` ends it, for every sign-out everywhere and for the link;
- ``UNDONE``: ``security_not_me_methods`` takes it back when the link is used: phone numbers and sign-in providers
  always, second factors and calendar links when added since the earliest open alert;
- ``KEPT``: it lets the person in or act and stays, for the reason given;
- ``NO_ACCESS``: it neither lets anybody into the account nor acts for it: a ticket, a pay link or a receipt that
  opens one record, a right staff gave the person, or history.

The third entry names the ``EVENTS`` that end it too, and why it stays at the others. Without one it stays at all
of them, for the reason of the row.
"""

import re

ENDED, UNDONE, KEPT, NO_ACCESS = "ended", "undone", "kept", "no_access"
RESET = "password_reset"  # with the mailed code or link
STAFF_PASSWORD = "password_set_by_staff"  # a manager's temporary password, a superadmin's new one
TWO_STEP = "two_step_reset"
SIGN_OUT = "sign_out_everywhere"
EVENTS = (RESET, STAFF_PASSWORD, TWO_STEP, SIGN_OUT)

_STAFF_GIVEN = "A right staff gave the person; it needs a signed-in session, and sessions end."
_RECORD = "Opens or updates one record, never the account."
_HISTORY = "History or a proof already given; it cannot be presented to sign in."

_ALWAYS = (EVENTS, "")
_PROOF = ((TWO_STEP,), "Runs out in minutes and needs the session that ended, or the person's own mailbox or phone.")
_METHOD = ((), "The person's own way in, perhaps for years; only the link says that somebody else was here.")
_FACTOR = ((TWO_STEP,), "A new password or a sign-out never weakens two-step sign-in.")
_CHAT = ((TWO_STEP,), "The chat was proved with a code, and security alerts go there too.")
_CALENDAR = ((), "Read without signing in; an honest calendar would go silent with every forgotten password.")

KINDS = {
    # The account's own columns.
    "accounts.User.password": (UNDONE, "Turned off.", ((RESET, STAFF_PASSWORD), "Only these set another one.")),
    "accounts.User.must_change_password": (NO_ACCESS, "A demand on the password, not a way in."),
    "accounts.User.credential_generation": (ENDED, "Moves on, which ends everything stamped with the old value.",
                                            _ALWAYS),
    "accounts.User.email": (UNDONE, "Goes back when it was changed after the alert (``email_change.restore``).",
                            _METHOD),
    "accounts.User.email_verified_at": (UNDONE, "Goes with the address.", _METHOD),
    "accounts.User.deletion_email_ciphertext": (NO_ACCESS, "The sealed address of an account being deleted."),
    "accounts.User.phone": (NO_ACCESS, "A contact number; only a confirmed phone_e164 signs in."),
    "accounts.User.phone_e164": (UNDONE, "Unlinked.", _METHOD),
    "accounts.User.phone_verified_at": (UNDONE, "Goes with the number.", _METHOD),
    # Ways to sign in.
    "accounts.WebAuthnCredential": (UNDONE, "Passkeys added since the earliest open alert.", _FACTOR),
    "accounts.UserMFA": (UNDONE, "An authenticator or recovery codes made since the earliest open alert.", _FACTOR),
    "accounts.SocialIdentity": (UNDONE, "Every linked provider.", _METHOD),
    "accounts.AppleRefreshCredential": (UNDONE, "Goes with its provider.", _METHOD),
    "accounts.PasswordResetEnvelope": (ENDED, "A reset code already sent stops working.", _ALWAYS),
    "accounts.MFAChallenge": (ENDED, "Half-finished sign-ins, enrolments and one-time sign-in links.", _ALWAYS),
    "accounts.EmailVerificationChallenge": (ENDED, "Codes already sent.", _PROOF),
    "accounts.PhoneVerificationChallenge": (ENDED, "Codes already sent.", _PROOF),
    "accounts.OidcBrowserAttempt": (ENDED, "A provider link that was started.", _PROOF),
    "accounts.SocialLoginNonce": (ENDED, "A provider sign-in started on a device.", _PROOF),
    "accounts.WebAuthnCeremony": (KEPT, "Adding a passkey needs the session that ended; signing in needs the passkey.",
                                  _PROOF),
    "accounts.StaffInvitation": (ENDED, "An open invitation to the account.",
                                 ((RESET, STAFF_PASSWORD, TWO_STEP), "Accepting it needs a sign-in.")),
    # Sessions, tokens and devices.
    "token_blacklist.OutstandingToken": (ENDED, "Every sign-in token.", _ALWAYS),
    "accounts.DeviceGrant": (ENDED, "Approved phone apps.", _ALWAYS),
    "accounts.DeviceRefreshFamily": (ENDED, "Their refresh tokens.", _ALWAYS),
    "accounts.DeviceRefreshToken": (ENDED, "Ends with its family.", _ALWAYS),
    "accounts.KnownDevice": (ENDED, "Remembered devices.", _ALWAYS),
    "accounts.ReauthenticationSession": (ENDED, "A recent confirmation of who is there.", _ALWAYS),
    "apiclients.PersonalAccessToken": (ENDED, "Personal access tokens.", _ALWAYS),
    "apiclients.OAuthConsent": (ENDED, "Connected apps.", _ALWAYS),
    "oauth2_provider.Grant": (ENDED, "Connected apps.", _ALWAYS),
    "oauth2_provider.AccessToken": (ENDED, "Connected apps.", _ALWAYS),
    "oauth2_provider.RefreshToken": (ENDED, "Connected apps.", _ALWAYS),
    "oauth2_provider.IDToken": (ENDED, "Connected apps.", _ALWAYS),
    "oauth2_provider.DeviceGrant": (ENDED, "Connected apps.", _ALWAYS),
    "makerspaces.StationOperatorLease": (ENDED, "The person's turn at a shared station.",
                                         ((TWO_STEP,), "It ends at the station and runs out by itself.")),
    # Places that receive what is the person's.
    "integrations.NotificationEndpoint": (ENDED, "Linked chats.", _CHAT),
    "integrations.NotificationEndpointChallenge": (ENDED, "A chat link that was started.", _PROOF),
    "integrations.PushDevice": (ENDED, "Push messages to phones.", _ALWAYS),
    "notifications.BrowserAlertSubscription": (ENDED, "Every browser that gets the person's alerts.", _ALWAYS),
    "notifications.BrowserFirebaseRegistration": (ENDED, "Every browser that gets the person's alerts.", _ALWAYS),
    "notifications.BrowserFirebaseInstallation": (NO_ACCESS, "Whose browser it is; only a registration gets alerts."),
    "events.MemberCalendarFeed": (UNDONE, "A calendar link made or renewed since the earliest open alert.",
                                  _CALENDAR),
    "events.PersonalCalendarFeed": (UNDONE, "A calendar link made or renewed since the earliest open alert.",
                                    _CALENDAR),
    "bookings.BookingCalendarFeed": (UNDONE, "A calendar link made or renewed since the earliest open alert.",
                                     _CALENDAR),
    "maintenance.MaintenanceCalendarFeed": (UNDONE, "A calendar link made or renewed since the earliest open alert.",
                                            _CALENDAR),
    # Taking the account over or closing it.
    "accounts.AccountMergeIntent": (UNDONE, "A merge in progress is cancelled, on either side.",
                                    ((), "Runs out in ten minutes.")),
    "accounts.AccountRestoreIntent": (KEPT, "Only for an account being deleted, with a provider it still has."),
    "accounts.SecurityAlert": (ENDED, "The other open alerts; an undo link of an even older address stays.",
                               ((RESET,), "The person answers an alert, with its link or by a completed reset.")),
    # At the desk.
    "devices.AdapterCredential": (KEPT, "A tag or PIN staff issue at the desk for machines; it opens no account."),
    "accounts.MemberClaimCode": (KEPT, "Staff hand it out for a record nobody signs in to yet."),
    # Neither a way in nor acting for the person.
    "accounts.KnownNetwork": (KEPT, "Only says which network is usual; it is forgotten with time."),
    "accounts.AppleRevocation": (NO_ACCESS, "Work to tell Apple that a link ended."),
    "accounts.SavedDetailUpdateIntent": (NO_ACCESS, _RECORD),
    "accounts.WebSessionActivityDay": (NO_ACCESS, _HISTORY),
    "accounts.PlatformPiiAccessGrant": (NO_ACCESS, _STAFF_GIVEN),
    "makerspaces.Makerspace": (NO_ACCESS, "The space's stand-in for visitors, never a person."),
    "card_designs.WalletPass": (KEPT, "Shows a card at the desk and signs nobody in; staff can reissue the card."),
    "card_designs.CardVerifyToken": (KEPT, "Opens the public check of a card; staff can reissue the card."),
    "makerspaces.MinorProfile": (NO_ACCESS, "Names the guardian who signs for a child, in a signed-in session."),
    "data_export.DataExportJob": (NO_ACCESS, "A file the person asked for; its download runs out by itself."),
    "backup.BackupArchive": (NO_ACCESS, "A file the person asked for; its download runs out by itself."),
    "backup.RestoreOperation": (NO_ACCESS, _HISTORY),
    "tenant_migration.TenantDumpCapture": (NO_ACCESS, "A file the person asked for; its download runs out by itself."),
    "makerspaces.ProjectInvite": (NO_ACCESS, "Accepting it needs a signed-in session, and sessions end."),
    "makerspaces.MembershipConsent": (NO_ACCESS, _HISTORY),
    "makerspaces.GuestPassInvite": (NO_ACCESS, "Lets a guest into a space, not into the account."),
    "makerspaces.GuardianConsent": (NO_ACCESS, _HISTORY),
    "makerspaces.ModuleSettingsGrant": (NO_ACCESS, _STAFF_GIVEN),
    "payments.DonationPledge": (NO_ACCESS, _RECORD),
    "payments.Donation": (NO_ACCESS, _RECORD),
    "presence.PresenceSession": (NO_ACCESS, _HISTORY),
    "hardware_requests.HardwareRequest": (NO_ACCESS, _RECORD),
    "integrations.NotificationEnvelope": (NO_ACCESS, _HISTORY),
    "integrations.MessagingConsent": (NO_ACCESS, "Names a number; messages go to the confirmed one only."),
    "integrations.DocumentEmailIntent": (NO_ACCESS, _HISTORY),
    "machines.MachineServiceRequest": (NO_ACCESS, _RECORD),
    "machines.CertificationGrant": (NO_ACCESS, _STAFF_GIVEN),
    "machines.MachineAccessGrant": (NO_ACCESS, _STAFF_GIVEN),
    "machines.GuestCertificationGrant": (NO_ACCESS, _STAFF_GIVEN),
    "machines.SupervisedSession": (NO_ACCESS, _HISTORY),
    "machines.MachineSession": (NO_ACCESS, _HISTORY),
    "machines.MachineSessionAmendment": (NO_ACCESS, _HISTORY),
    "events.EventRegistration": (NO_ACCESS, _RECORD),
    "events.EventAttendanceCertificate": (NO_ACCESS, _RECORD),
    "events.EventStaffGrant": (NO_ACCESS, _STAFF_GIVEN),
    "events.EventSpeaker": (NO_ACCESS, _RECORD),
    "events.BadgePrintJob": (NO_ACCESS, _RECORD),
    "events.EventCredentialCommand": (NO_ACCESS, _HISTORY),
    "events.ParticipantSponsorResumeConsent": (NO_ACCESS, _HISTORY),
    "events.SponsorResumeConsentHistory": (NO_ACCESS, _HISTORY),
    "events.MentorImportPreview": (NO_ACCESS, _RECORD),
    "events.GalleryConsentRevision": (NO_ACCESS, _HISTORY),
    "events.EventTicketTransfer": (NO_ACCESS, _RECORD),
    "event_reimbursements.GrantRequest": (NO_ACCESS, _RECORD),
    "event_reimbursements.GrantAwardRevision": (NO_ACCESS, _HISTORY),
    "bookings.Booking": (NO_ACCESS, _RECORD),
    "bookings.BookingSpaceStaffGrant": (NO_ACCESS, _STAFF_GIVEN),
    "tenant_migration.SourceMigrationGate": (NO_ACCESS, _HISTORY),
    "tenant_migration.ImportIdentityDecision": (NO_ACCESS, _HISTORY),
    "shop.ShopOrder": (NO_ACCESS, _RECORD),
    "oauth2_provider.Application": (KEPT, "A space's app; what it may do for a person ends with the consent."),
}

_COLUMN = re.compile(r"^(?!lease_|claim_token$|download_ticket).*(token|secret|nonce|public_key|code_digest|device_code"
                     r"|user_code|jti|recovery_digests|pin_digest)")
_NAME = re.compile(r"Token|Credential|Grant|Session|Identity|Device|Endpoint|Subscription|Feed|Challenge|Invit"
                   r"|MFA|Consent|Passkey|Ceremony|Intent$|Envelope|Installation|Registration$|Lease|Alert"
                   r"|KnownNetwork|MinorProfile")
_CARD = "makerspaces.MemberCard"
_ACCOUNT_COLUMN = re.compile(r"password|phone|email|secret|token|credential")


def at(label, event):
    """``(ends, why)`` for one kind at one of the ``EVENTS``."""
    _decision, why, *more = KINDS[label]
    ends, stays = more[0] if more else ((), why)
    return (True, why) if event in ends else (False, stays)


def discovered(models, user, membership):
    """The labels in ``models`` that need a row in ``KINDS``. Who only made a row (``*_by``) is not
    its person, but who asked for one (``requested_by``) is."""
    found, relations = set(), {}
    for model in models:
        columns = [field for field in model._meta.concrete_fields]
        targets = {field.related_model for field in columns if field.is_relation and (
            field.name == "requested_by" or not field.name.endswith("_by"))}
        relations[model] = targets
        if model is user:
            found |= {f"{model._meta.label}.{field.name}" for field in columns if _ACCOUNT_COLUMN.search(field.name)}
        elif targets & {user, membership} and (_secret(columns) or _NAME.search(model.__name__)):
            found.add(model._meta.label)
    # Something with a secret that hangs from a way in, such as a refresh token from its device, or from a card.
    ways_in = {model for model in models
               if model._meta.label == _CARD or KINDS.get(model._meta.label, ("",))[0] in (ENDED, UNDONE)}
    return found | {model._meta.label for model, targets in relations.items()
                    if model is not user and targets & ways_in and _secret(model._meta.concrete_fields)}


def _secret(columns):
    return any(_COLUMN.match(field.name) for field in columns if not field.is_relation)
