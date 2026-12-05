"""Keep an immutable QR scan and its accountability entry in one transaction."""
from django.db import transaction

from apps.audit import services as audit
from apps.boxes.models import QrScanEvent


@transaction.atomic
def record_scan(actor, qr, context, *, request_id=None):
    scan = QrScanEvent.objects.create(
        makerspace=qr.makerspace, qr_code=qr, actor=actor,
        context=context, request_id=request_id,
    )
    audit.record(actor, "qr.scanned", makerspace=qr.makerspace, target=qr,
                 meta={"context": scan.context, "scan_id": scan.id})
    return scan
