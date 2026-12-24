"""What a prize claim shows: its state and masked details, never the stored values."""
import json

from .prize_tax import mask_pan


def claim_projection(claim):
    """Masked only. Call with the tenant key prepared; without it the details show as 'on file'."""
    from apps.payments.event_payouts.templates import masked_details
    from apps.encryption.events_admission import EventsAdmissionRequired
    on_file = bool(claim and claim.submitted_at and not claim.cleared_at)
    masked, pan = "", ""
    if on_file:
        try:
            masked = masked_details(json.loads(claim.details), country=claim.country, method=claim.method)
            pan = mask_pan(claim.pan)
        except EventsAdmissionRequired:
            raise
        except Exception:  # no key in this request: never fall back to plaintext
            masked, pan = "On file", ("On file" if claim.pan else "")
    return {"share_id": claim.share_id if claim else None, "version": claim.version if claim else 0,
            "state": ("verified" if claim.verified_at else "submitted") if on_file else "not_given",
            "country": claim.country if on_file else "", "method": claim.method if on_file else "",
            "masked_details": masked, "pan_masked": pan, "verified": bool(on_file and claim.verified_at)}
