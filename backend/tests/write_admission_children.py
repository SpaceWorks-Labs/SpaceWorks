"""Tables that belong to a space only through the row above them.

`tenant_rls.scope_registry.predicates` names the tables with a space column of their own and the exported ones. A child
table that is neither, such as the photos of a batch, had no owner there, so the write tracker passed over its writes
without a word. Its owner is read here from the rows its required foreign keys point to. A new child table is watched
from its first day; `UNWATCHED_CHILDREN` names the older ones nobody has gone through on PostgreSQL yet. It may only
become shorter.
"""
from django.apps import apps

from apps.tenant_rls.scope_registry import EXEMPT

PERSON = "accounts.User"  # a person belongs to no space, so neither does what hangs on a person alone

# Read on 1 January 2027: these places write the child without holding the space. They are to be fixed first.
UNHELD_CHILDREN = {
    "evidence.EvidenceUploadFinalization": "evidence/finalization.py: _claim, _complete, _release_claim",
    "integrations.PushDeliveryAttempt": "integrations/push.py: deliver_native_push (claim, complete)",
    "makerspaces.StationSessionRevocation": "makerspaces/station_lease_cleanup.py: the hourly removal",
    "notifications.MemberPushDelivery": "notifications/member_push.py: _deliver (get_or_create, skip, claim, hold_expired)",
    "operations.ReportDelivery": "operations/report_delivery_mail.py: prepare (expires_at)",
}
UNWATCHED_CHILDREN = frozenset(UNHELD_CHILDREN) | frozenset("""
    accounts.AppleRefreshCredential accounts.DeviceAttestationChallenge audit.AuditBatchLeaf
    audit.AuditSigningKeyRotationEvent audit.AuditVerificationRunEvent backup.RestoreOperation
    bookings.BookingSubmission card_designs.WalletDeviceRegistration devices.DeviceRequestNonce
    event_reimbursements.ReimbursementWorkItem events.AdmissionWaitlistSweep events.BadgePrintJob
    events.BadgePrintResource events.CertificateIssueBatch events.CertificateIssueBatchItem
    events.EventAudienceOrganization events.EventBroadcastPreview events.EventCommandReceipt
    events.EventCredentialCommand events.EventOrganizer events.EventPresentationCommand
    events.EventRegistrationCredential events.EventSeriesOrganizer events.HackathonTeamInvite events.JudgingNotice
    events.MemberCalendarFeed events.StageActivationJob events.StageReconcileCursor
    hosting_requests.HostingRequestRevision integrations.MessagingSenderCredential makerspaces.StationCredential
    managed_hosting.HostingInvoiceReceipt payments.PayoutExportBatchItem presence.AnthiasAssetLink
    presence.DisplayScreen_players tenant_migration.ImportIdentityDecision tenant_migration.TenantImportObject
    tenant_migration.TenantMigrationExportJob
""".split())


def child_owners(owned):
    """label -> (table, {foreign key column: parent hops}) for every child table, nearest parents first."""
    known, found = dict(owned), {}
    while True:
        level = {}
        for model in apps.get_models(include_auto_created=True):
            meta = model._meta
            if meta.proxy or not meta.managed or meta.db_table in known or meta.label in EXEMPT:
                continue
            owners = {}
            for field in meta.local_concrete_fields:
                parent = field.related_model._meta if field.is_relation and field.related_model else None
                if parent is None or field.null or parent.label == PERSON or parent.db_table not in known:
                    continue
                owners[field.column] = [((parent.db_table, field.target_field.column, column), *hops)
                                        for column, paths in known[parent.db_table].items() for hops in paths]
            if owners:
                level[meta.db_table] = owners
                found[meta.label] = (meta.db_table, owners)
        if not level:
            return found
        known.update(level)


def watched_children(owned):
    return dict(row for label, row in child_owners(owned).items() if label not in UNWATCHED_CHILDREN)
