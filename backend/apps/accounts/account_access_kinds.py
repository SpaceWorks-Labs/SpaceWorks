"""Every kind of thing that lets somebody into an account or act for its person, and what "This wasn't me" does with it.

One row per model that points at a person (or at their membership) and holds a secret or is named like a way
in, and one per such column of the account itself. ``tests/accounts/test_account_access_kinds.py`` finds the
models by their fields and names and fails for one that has no row here, so a new kind cannot be added without
deciding this question.

- ``ENDED``: ``credential_revocation`` ends it, for every sign-out everywhere and for the link;
- ``UNDONE``: ``security_not_me_methods`` takes it back when the link is used: phone numbers, sign-in providers
  and browser alerts always, second factors and calendar links when added since the earliest open alert;
- ``KEPT``: it lets the person in or act and stays, for the reason given;
- ``NO_ACCESS``: it neither lets anybody into the account nor acts for it: a ticket, a pay link or a receipt that
  opens one record, a right staff gave the person, or history.
"""

import re

ENDED, UNDONE, KEPT, NO_ACCESS = "ended", "undone", "kept", "no_access"

_STAFF_GIVEN = "A right staff gave the person; it needs a signed-in session, and sessions end."
_RECORD = "Opens or updates one record, never the account."
_HISTORY = "History or a proof already given; it cannot be presented to sign in."

KINDS = {
    # The account's own columns.
    "accounts.User.password": (UNDONE, "Turned off."),
    "accounts.User.must_change_password": (NO_ACCESS, "A demand on the password, not a way in."),
    "accounts.User.credential_generation": (ENDED, "Moves on, which ends everything stamped with the old value."),
    "accounts.User.email": (UNDONE, "Goes back when it was changed after the alert (``email_change.restore``)."),
    "accounts.User.email_verified_at": (UNDONE, "Goes with the address."),
    "accounts.User.deletion_email_ciphertext": (NO_ACCESS, "The sealed address of an account being deleted."),
    "accounts.User.phone": (NO_ACCESS, "A contact number; only a confirmed phone_e164 signs in."),
    "accounts.User.phone_e164": (UNDONE, "Unlinked."),
    "accounts.User.phone_verified_at": (UNDONE, "Goes with the number."),
    # Ways to sign in.
    "accounts.WebAuthnCredential": (UNDONE, "Passkeys added since the earliest open alert."),
    "accounts.UserMFA": (UNDONE, "An authenticator or recovery codes made since the earliest open alert."),
    "accounts.SocialIdentity": (UNDONE, "Every linked provider."),
    "accounts.AppleRefreshCredential": (UNDONE, "Goes with its provider."),
    "accounts.PasswordResetEnvelope": (ENDED, "A reset code already sent stops working."),
    "accounts.MFAChallenge": (ENDED, "Half-finished sign-ins, enrolments and one-time sign-in links."),
    "accounts.EmailVerificationChallenge": (ENDED, "Codes already sent."),
    "accounts.PhoneVerificationChallenge": (ENDED, "Codes already sent."),
    "accounts.OidcBrowserAttempt": (ENDED, "A provider link that was started."),
    "accounts.SocialLoginNonce": (ENDED, "A provider sign-in started on a device."),
    "accounts.WebAuthnCeremony": (KEPT, "Adding a passkey needs the session that ended; signing in needs the passkey."),
    "accounts.StaffInvitation": (ENDED, "An open invitation to the account."),
    # Sessions, tokens and devices.
    "token_blacklist.OutstandingToken": (ENDED, "Every sign-in token."),
    "accounts.DeviceGrant": (ENDED, "Approved phone apps."),
    "accounts.DeviceRefreshFamily": (ENDED, "Their refresh tokens."),
    "accounts.DeviceRefreshToken": (ENDED, "Ends with its family."),
    "accounts.KnownDevice": (ENDED, "Remembered devices."),
    "accounts.ReauthenticationSession": (ENDED, "A recent confirmation of who is there."),
    "apiclients.PersonalAccessToken": (ENDED, "Personal access tokens."),
    "apiclients.OAuthConsent": (ENDED, "Connected apps."),
    "oauth2_provider.Grant": (ENDED, "Connected apps."),
    "oauth2_provider.AccessToken": (ENDED, "Connected apps."),
    "oauth2_provider.RefreshToken": (ENDED, "Connected apps."),
    "oauth2_provider.IDToken": (ENDED, "Connected apps."),
    "oauth2_provider.DeviceGrant": (ENDED, "Connected apps."),
    "makerspaces.StationOperatorLease": (ENDED, "The person's turn at a shared station."),
    # Places that receive what is the person's.
    "integrations.NotificationEndpoint": (ENDED, "Linked chats."),
    "integrations.NotificationEndpointChallenge": (ENDED, "A chat link that was started."),
    "integrations.PushDevice": (ENDED, "Push messages to phones."),
    "notifications.BrowserAlertSubscription": (UNDONE, "Every browser that gets the person's alerts."),
    "notifications.BrowserFirebaseRegistration": (UNDONE, "Every browser that gets the person's alerts."),
    "notifications.BrowserFirebaseInstallation": (NO_ACCESS, "Whose browser it is; only a registration gets alerts."),
    "events.MemberCalendarFeed": (UNDONE, "A calendar link made or renewed since the earliest open alert."),
    "events.PersonalCalendarFeed": (UNDONE, "A calendar link made or renewed since the earliest open alert."),
    "bookings.BookingCalendarFeed": (UNDONE, "A calendar link made or renewed since the earliest open alert."),
    "maintenance.MaintenanceCalendarFeed": (UNDONE, "A calendar link made or renewed since the earliest open alert."),
    # Taking the account over or closing it.
    "accounts.AccountMergeIntent": (UNDONE, "A merge in progress is cancelled, on either side."),
    "accounts.AccountRestoreIntent": (KEPT, "Only for an account being deleted, with a provider it still has."),
    "accounts.SecurityAlert": (ENDED, "The other open alerts; an undo link of an even older address stays."),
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

_COLUMN = re.compile(r"^(?!lease_|claim_token$|download_).*(token|secret|nonce|public_key|code_digest|device_code"
                     r"|user_code|jti|recovery_digests|pin_digest)")
_NAME = re.compile(r"Token|Credential|Grant|Session|Identity|Device|Endpoint|Subscription|Feed|Challenge|Invit"
                   r"|MFA|Consent|Passkey|Ceremony|Intent$|Envelope|Installation|Registration$|Lease|Alert"
                   r"|KnownNetwork")
_ACCOUNT_COLUMN = re.compile(r"password|phone|email|secret|token|credential")


def discovered(models, user, membership):
    """The labels in ``models`` that need a row in ``KINDS``. Who only made a row (``*_by``) is not its person."""
    found, relations = set(), {}
    for model in models:
        columns = [field for field in model._meta.concrete_fields]
        targets = {field.related_model for field in columns if field.is_relation and not field.name.endswith("_by")}
        relations[model] = targets
        if model is user:
            found |= {f"{model._meta.label}.{field.name}" for field in columns if _ACCOUNT_COLUMN.search(field.name)}
        elif targets & {user, membership} and (_secret(columns) or _NAME.search(model.__name__)):
            found.add(model._meta.label)
    # Something with a secret that hangs from a way in, such as a refresh token from its device.
    ways_in = {model for model in models if KINDS.get(model._meta.label, ("",))[0] in (ENDED, UNDONE)}
    return found | {model._meta.label for model, targets in relations.items()
                    if model is not user and targets & ways_in and _secret(model._meta.concrete_fields)}


def _secret(columns):
    return any(_COLUMN.match(field.name) for field in columns if not field.is_relation)
