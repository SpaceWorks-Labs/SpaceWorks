"""Tables that belong to a space only through the row above them.

`tenant_rls.scope_registry.predicates` names the tables with a space column of their own and the exported ones. A child
table that is neither, such as the photos of a batch, had no owner there, so the write tracker passed over its writes
without a word. Its owner is read here from the rows its required foreign keys point to. A new child table is watched
from its first day; `UNWATCHED_CHILDREN` names the older ones that need no watching, each with its reason. It may only
become shorter.
"""
from django.apps import apps

from apps.tenant_rls.scope_registry import EXEMPT

PERSON = "accounts.User"  # a person belongs to no space, so neither does what hangs on a person alone

ONCE = "Written once and never changed: "  # a wrong writer can add a row, never rewrite one
WITH_PARENT = "Written in the transaction that writes its watched parent: "

UNWATCHED_CHILDREN = {
    "audit.AuditBatchLeaf": WITH_PARENT + "the sealed batch and its leaves are created together (audit/batches.py).",
    "audit.AuditSigningKeyRotationEvent": ONCE + "one step of a key rotation, appended by audit/rotation_lifecycle.py.",
    "audit.AuditVerificationRunEvent": ONCE + "one state of a verification run, appended by append_event.",
    "bookings.BookingSubmission": WITH_PARENT + "the receipt is saved with the booking it answers for.",
    "devices.DeviceRequestNonce": ONCE + "a spent nonce; claim_signed_request holds the space while it adds one.",
    "events.EventBroadcastPreview": ONCE + "what the sender saw; a changed draft gets a new preview.",
    "events.EventPresentationCommand": ONCE + "the answer a repeated photo command gets again.",
    "events.JudgingNotice": ONCE + "what must be told; its delivery is kept in the watched notification tables.",
    "hosting_requests.HostingRequestRevision":
        WITH_PARENT + "workflow.py adds it with the request's new state, retention.py clears its note with the request's. "
        "One exception: merging two accounts moves `actor` to the kept account. It holds the spaces of both people, "
        "which need not include the one this request names.",
    "managed_hosting.HostingInvoiceReceipt": WITH_PARENT + "record_payment settles the invoice and adds its receipt.",
    "payments.PayoutExportBatchItem": WITH_PARENT + "the export batch and its items are created together.",
}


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
