"""The audit row a ledger download writes, the same action the report downloads write (decision 2219)."""
from django.db import transaction

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.models import Makerspace
from apps.operations.report_exports_provenance import LEDGER_REPORT_KEY
from apps.tenant_migration.gate_runtime import tenant_write


def record_ledger_download(actor, space_ids, fmt, provenance):
    """One row per space in the file; an all-spaces file with no rows is recorded once, with no space."""
    meta = {"report_key": LEDGER_REPORT_KEY, "format": fmt, "filters": provenance.filters}
    for space_id in space_ids or [None]:
        # A GET bypasses the request write gate, so hold the service gate through the audit commit.
        with tenant_write(space_id) if space_id is not None else transaction.atomic():
            space = None
            if space_id is not None:
                lock_makerspaces((space_id,), role="write")
                space = Makerspace.objects.get(pk=space_id)
            audit.record(actor, "report.downloaded", makerspace=space, meta=meta)
