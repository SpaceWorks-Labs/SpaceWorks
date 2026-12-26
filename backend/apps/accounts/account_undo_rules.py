"""What each action of the ``/api/v1/auth/`` routes means for the links in a person's open security alerts.

The rule (decision 2307): until such a link has expired, nothing whoever holds the account can do may weaken it. That
is the undo link of a changed e-mail address and the link of every ordinary alert ("This wasn't me"). What
such an action would remove is kept for the undo and only then ended. ``tests/accounts/test_account_undo_rules.py``
fails for a route here that changes something and has no row, so a new action cannot be added without deciding this.

- ``NOTHING``: it touches neither the alerts nor anything the link needs;
- ``ADDED``: it adds a way in, and the link takes that back (``account_access_kinds``);
- ``REMOVED``: it takes a way in away. The link needs none of them, it signs the person in by the mailbox;
- ``GUARDED``: it could weaken the link, and the code named in the reason keeps it from doing so.
"""

NOTHING, ADDED, REMOVED, GUARDED = "nothing", "added", "removed", "guarded"

_SIGNS_IN = (NOTHING, "Starts or finishes a sign-in; sessions end with the link.")
_PROVES = (NOTHING, "Confirms who is there; the proof ends with the session.")
_LINKS = (ADDED, "Links a provider; the link unlinks every one.")

ACTIONS = {
    # The address itself.
    "auth-email-change": (NOTHING, "Only mails the new address."),
    "auth-email-change-confirm": (GUARDED, "Every address left has a link of its own; going back to one needs its "
                                           "mailbox (``email_change_undo.returned_to``)."),
    "auth-email-verification-resend": (NOTHING, "Mails a code to the present address."),
    "auth-email-verification-confirm": (NOTHING, "Confirms the present address."),
    "auth-member-sign-up": (GUARDED, "A new account may enter the old address, but an unconfirmed holder gives it up "
                                     "(``email_change._blocks``)."),
    # The password.
    "auth-change-password": (NOTHING, "Ends no alert."),
    "auth-forgot-password": (GUARDED, "A code asked for a moment ago does not hold back the one the link asks for "
                                      "(``security_not_me.use``)."),
    "auth-reset-password": (GUARDED, "Needs the account's mailbox. Ends the ordinary alerts sent there, never an undo "
                                     "link, which still counts them (``security_not_me.expire_outstanding``)."),
    # The whole account.
    "auth-account-deletion": (GUARDED, "Every open alert stays, the old address and the present one are told, the "
                                       "purge waits for the last link, and using one has the restore mail sent "
                                       "(``email_change_undo.discard_alerts``)."),
    "auth-account-restore-email": (NOTHING, "Needs the account's mailbox and ends no alert."),
    "auth-account-restore-phone": (NOTHING, "Ends no alert; refused while the account has an address."),
    "auth-account-restore-social-start": (NOTHING, "Ends no alert; refused while the account has an address."),
    "auth-account-restore-social-complete": (NOTHING, "Ends no alert; refused while the account has an address."),
    "auth-account-merge-start": (GUARDED, "An account whose address just moved is no source "
                                          "(``account_merge_eligibility.source_refusal``)."),
    "auth-account-merge-prove": (GUARDED, "Refused as at the start, and by password while a factor or recovery codes "
                                          "are newer than an open alert (``account_merge_authority.new_factor``)."),
    "auth-account-merge-passkey-options": (NOTHING, "Asks for a passkey."),
    "auth-account-merge-resend": (NOTHING, "Mails the codes again."),
    "auth-account-merge-confirm": (GUARDED, "Both refused again under the locks."),
    "auth-account-merge-cancel": (NOTHING, "Ends the merge."),
    # The alerts.
    "auth-security-alerts-not-me": (GUARDED, "Another alert never ends the link of an earlier address "
                                             "(``security_not_me.expire_outstanding``)."),
    "auth-security-alerts-sign-in": _SIGNS_IN,
    # Second factors.
    "auth-mfa": (ADDED, "Starts an authenticator; one added since goes."),
    "auth-mfa-enroll": (ADDED, "Starts an authenticator; one added since goes."),
    "auth-mfa-confirm": (ADDED, "An authenticator added since goes, with its codes."),
    "auth-mfa-verify": _SIGNS_IN,
    "auth-mfa-recovery": (ADDED, "Recovery codes made since go."),
    "auth-mfa-disable": (REMOVED, "The owner sets two-step sign-in up again."),
    "auth-mfa-passkey-options": _SIGNS_IN,
    "auth-passkey-detail": (REMOVED, "The owner adds the passkey again."),
    "auth-passkeys-register-options": (ADDED, "Passkeys added since go."),
    "auth-passkeys-register-verify": (ADDED, "Passkeys added since go."),
    "auth-passkeys-authenticate-options": _SIGNS_IN,
    "auth-passkeys-authenticate-verify": _SIGNS_IN,
    # Phone and providers.
    "auth-phone-link-start": (NOTHING, "Sends a code."),
    "auth-phone-link-confirm": (ADDED, "The link unlinks every number."),
    "auth-phone-unlink": (REMOVED, "The link unlinks it as well."),
    "social-github-link-start": _LINKS,
    "social-oidc-link-start": _LINKS,
    "social-link-callback": _LINKS,
    "social-hosted-link": _LINKS,
    "social-providers": _LINKS,
    "social-provider-detail": (REMOVED, "The link unlinks it as well."),
    # Tokens and apps that act as the person.
    "auth-access-tokens": (ADDED, "Every token ends with the link."),
    "auth-access-token-revoke": (NOTHING, "Ends one token."),
    "auth-oauth-consent": (ADDED, "Every connected app ends with the link."),
    "auth-connected-app-revoke": (NOTHING, "Ends one connected app."),
    "device-staff-grant": (ADDED, "Every approved phone app ends with the link."),
    "device-event-grant": (ADDED, "Every approved phone app ends with the link."),
    "device-grant-detail": (NOTHING, "Ends one phone app."),
    "auth-device-detail": (NOTHING, "Forgets one device."),
    # Rights in a space. The link leaves them as they are.
    "auth-staff-invitation-accept": (NOTHING, "Adds a role to the account."),
    "auth-organization-invitation-redeem": (NOTHING, "Adds a seat to the account."),
    "auth-organizations-self-service": (NOTHING, "Makes an organization."),
    "auth-walk-in-contact-confirm": (NOTHING, "Lets loan mail go to a walk-in's address; refused for an account, and it "
                                              "signs nobody in."),
    "auth-claim-redeem": (NOTHING, "Opens a record nobody signs in to yet."),
    "auth-me": (NOTHING, "The language and a reminder."),
    # Signing in and out.
    **dict.fromkeys((
        "auth-login", "auth-login-code-resend", "auth-refresh", "auth-logout", "auth-logout-all",
        "auth-phone-login-start", "auth-phone-login-confirm", "social-nonce", "social-google", "social-apple", "social-github-browser-start",
        "social-github-browser-callback", "social-github-device-start", "social-github-device", "social-oidc",
        "social-oidc-browser-start", "social-oidc-browser-callback", "social-hosted-exchange",
        "device-attestation-challenge", "device-login", "device-passkey-options", "device-passkey-login",
        "device-refresh", "device-logout"), _SIGNS_IN),
    **dict.fromkeys((
        "auth-reauth", "auth-reauth-social-start", "auth-reauth-social-complete", "auth-reauth-social-factor",
        "auth-reauth-phone-start", "auth-reauth-phone-confirm", "auth-reauth-enrollment-email",
        "auth-reauth-enrollment-confirm", "auth-reauth-passkey-options", "auth-reauth-passkey"), _PROVES),
}
