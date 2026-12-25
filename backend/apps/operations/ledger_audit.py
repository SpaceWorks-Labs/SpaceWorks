"""The audit row a ledger download writes, the same action the report downloads write (decision 2219)."""
from django.db import transaction

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.models import Makerspace
from apps.operations.report_exports_provenance import LEDGER_REPORT_KEY
from apps.space_controls.write_policy import BOTH, permitted
from apps.tenant_migration.gate_runtime import fanout_tenant_write


def record_ledger_download(actor, space_ids, fmt, provenance):
    """One row per space in the file; an all-spaces file with no rows is recorded once, with no space.

    A space whose writes are paused for a move or a backup cannot take a row. That never refuses the download:
    the others are recorded, and one platform row names the skipped space as its target.
    """
    meta = {"report_key": LEDGER_REPORT_KEY, "format": fmt, "filters": provenance.filters}
    if not space_ids:
        audit.record(actor, "report.downloaded", meta=meta)
        return
    counts, recorded = {}, set()
    for space_id in space_ids:
        # A GET bypasses the request write gate, so hold the service gate through the audit commit.
        # The row is evidence of a read that happens anyway, so a paused or read-only space keeps it too.
        with permitted(BOTH):
            with fanout_tenant_write(space_id, operation="ledger_download_audit", counts=counts) as should_process:
                if should_process:
                    _record_space(actor, space_id, meta, recorded)
    for space_id in sorted(set(space_ids) - recorded):
        audit.record(actor, "report.downloaded", target=Makerspace.objects.get(pk=space_id),
                     meta={**meta, "not_recorded_in_space": "writes_paused"})


def _record_space(actor, space_id, meta, recorded):
    with transaction.atomic():
        lock_makerspaces((space_id,), role="write")
        audit.record(actor, "report.downloaded", makerspace=Makerspace.objects.get(pk=space_id), meta=meta)
    recorded.add(space_id)
