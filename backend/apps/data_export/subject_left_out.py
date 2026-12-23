"""Every model that can point at a person either reaches their own export or says here why it does not.

The person columns come from ``accounts.merge_registry``, the build-checked list of every link to an account, so a
new model cannot be missed by the export while erasure and merging know about it. Links through a membership and
stored e-mail, phone and name columns are added. ``problems()`` is the guard; ``left_out_report()`` is what the
person reads in the file.
"""

import re

from django.apps import apps
from django.utils.translation import gettext, gettext_noop

from .subject_person_paths import OWN_ROWS, REACHED_THROUGH
from .subject_private_columns import PRIVATE_COLUMNS

STAFF_WORK = gettext_noop("Records of work done for the space. They show who created, approved or handled something.")
SECURITY = gettext_noop("Codes, keys, sessions and other sign-in records. Copying them could let someone act as you.")
DEVICE_ADDRESS = gettext_noop("Technical addresses of your phone or browser, or private calendar links.")
ACCOUNT = gettext_noop("Belongs to your account, not to this space. It is in the account profile part of this file, "
                       "or in the saved details you can download from your account page.")
SHARED = gettext_noop("Shared by several people, so a copy would also show the others. Your own part is in this file.")
OTHER_PEOPLE = gettext_noop("It names another person.")
NOT_MATCHED = gettext_noop("Filed under an e-mail address, not under your account, so it cannot be matched to you for "
                           "certain. Ask the space.")
BUSINESS = gettext_noop("Contact details of a business or of the space itself.")
PLATFORM = gettext_noop("Internal records of the platform. They hold an account number and nothing else about you.")

_LEFT_OUT = {
    SECURITY: """accounts.AppleRevocation accounts.DeviceRefreshFamily accounts.EmailVerificationChallenge
        accounts.MFAChallenge accounts.MemberClaimCode accounts.OidcBrowserAttempt accounts.PasswordResetEnvelope
        accounts.PhoneVerificationChallenge accounts.PlatformPiiAccessGrant accounts.ReauthenticationSession
        accounts.StaffInvitation accounts.StaffMfaGrace accounts.UserMFA accounts.WebAuthnCeremony
        accounts.User_groups accounts.User_user_permissions bookings.BookingSpaceStaffGrantInvite
        devices.AdapterCredential encryption.AccountPiiKey events.EventStaffGrantInvite events.HackathonTeamInvite
        integrations.NotificationEndpointChallenge oauth2_provider.AccessToken oauth2_provider.Application
        oauth2_provider.DeviceGrant oauth2_provider.Grant oauth2_provider.IDToken oauth2_provider.RefreshToken
        organizations.OrganizationInvitation payments.StripeConnectOAuthState token_blacklist.OutstandingToken""",
    DEVICE_ADDRESS: """bookings.BookingCalendarFeed events.MemberCalendarFeed events.PersonalCalendarFeed
        integrations.PushDevice maintenance.MaintenanceCalendarFeed notifications.BrowserAlertSubscription
        notifications.BrowserFirebaseInstallation notifications.BrowserFirebaseRegistration""",
    ACCOUNT: """accounts.AccountProfilePhoto accounts.AccountSavedDetailsExportJob accounts.MemberSavedAsset
        accounts.MemberSavedDetail accounts.SavedDetailCommandReceipt accounts.SavedDetailUpdateIntent
        makerspaces.AccountProfile makerspaces.ProjectTeammate""",
    SHARED: "events.HackathonTeam events.SubmissionSnapshot",
    OTHER_PEOPLE: "makerspaces.ProjectInvite makerspaces.TeammateBlock",
    NOT_MATCHED: """hosting_requests.HostingRequest makerspaces.InvitationRequest
        makerspaces.PendingImportedMembership tenant_migration.ImportIdentityDecision""",
    BUSINESS: """integrations.PlatformEmailSettings makerspaces.Makerspace makerspaces.MembershipPlan
        organizations.Organization payments.Sponsor procurement.Vendor
        warranty.Warranty""",
    STAFF_WORK: """admin.LogEntry devices.AdapterWatch events.EventRolePosting machines.SupervisedSession
        maintenance.IncidentAction maintenance.IssueAssignment maintenance.WorkOrder procurement.ToBuyItem""",
    PLATFORM: """accounts.AccountMergeIntent accounts.AccountMergeRecord accounts.AccountPurgeObject
        accounts.AccountPurgeProgress accounts.AccountRestoreIntent backup.DeploymentRecoveryState
        data_export.DataExportJob encryption.PiiAccountWriteFence encryption.PiiGlobalWriteFence
        encryption.PiiMakerspaceWriteFence integrations.DocumentEmailIntent integrations.NotificationIngress
        makerspaces.ImportedUserReconciliation tenant_migration.MigratedOutHandoff
        tenant_migration.ReceiptConsumption""",
}
LEFT_OUT = {label: reason for reason, labels in _LEFT_OUT.items() for label in labels.split()}

# Columns that record who did something. A model whose only people are here is work done for the space.
STAFF_COLUMNS = frozenset("""
    acknowledged_by actor added_by approved_by archived_by assigned_by cancelled_by checked_by closed_by confirmed_by
    created_by decided_by ended_by fulfilled_by granted_by handled_by hidden_by invited_by issued_by locked_by
    logged_by opened_by performed_by proposed_by published_by read_only_by recorded_by released_by removed_by
    requested_by resolved_by responded_by retired_by reviewed_by reviewer revoked_by saved_by scheduled_by sent_by
    set_by started_by stopped_by suspended_by updated_by uploaded_by verified_by voided_by
""".split())
CONTACT_COLUMN = re.compile(
    r"(^|_)(email|phone|phone_e164|first_name|last_name|contact|contact_name)$"
    r"|^(attendee|collector|donor|guest|holder|payee|person|printed|recipient|reporter|requester|speaker|visitor)_name$")
#: The account row and the audit log have their own rules in ``subject_selectors.subject_query``.
SPECIAL = frozenset({"accounts.User", "audit.AuditLog"})


def person_links():
    """``{model label: columns that point at or name a person}`` for every installed model."""
    from apps.accounts.merge_registry import discovered
    relations, id_columns = discovered()
    found = {}
    for label, name in relations | id_columns:
        found.setdefault(label, set()).add(name)
    membership = apps.get_model("makerspaces.MakerspaceMembership")
    for model in apps.get_models():
        for field in model._meta.concrete_fields:
            if field.is_relation:
                named = field.related_model is membership
            else:
                named = field.get_internal_type() != "BooleanField" and CONTACT_COLUMN.search(field.name)
            if named:
                found.setdefault(model._meta.label, set()).add(field.name)
    return found


def problems():
    """Models in neither place, in both, or listed for no reason."""
    from .subject_runtime import RUNTIME_FIELDS
    from .subject_selectors import SUBJECT_PATHS
    exported = {*SUBJECT_PATHS, *RUNTIME_FIELDS, *OWN_ROWS, *REACHED_THROUGH, *SPECIAL}
    links = person_links()
    result = [f"{label} ({', '.join(sorted(columns))}): give it a path or a reason"
              for label, columns in sorted(links.items())
              if label not in exported and label not in LEFT_OUT and not columns <= STAFF_COLUMNS]
    result += [f"{label}: exported and listed as left out" for label in sorted(exported & set(LEFT_OUT))]
    installed = {model._meta.label for model in apps.get_models(include_auto_created=True)}
    result += [f"{label}: left out, but no person is in it" for label in sorted(set(LEFT_OUT) & installed - set(links))]
    return result


def left_out_report():
    """What the person's file says it does not hold, in their language."""
    kinds = {}
    for label, reason in LEFT_OUT.items():
        kinds.setdefault(reason, []).append(label)
    return {
        "records": [{"why": gettext(reason), "kinds": sorted(labels)} for reason, labels in kinds.items()],
        "fields": [{"kind": label, "why": gettext(reason), "fields": names.split()}
                   for label, groups in sorted(PRIVATE_COLUMNS.items()) for reason, names in groups.items()],
    }
