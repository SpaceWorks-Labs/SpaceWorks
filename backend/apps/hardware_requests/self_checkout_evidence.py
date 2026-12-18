"""Shared evidence ownership and single-use checks for self-checkout."""

import json

from django.core.serializers.json import DjangoJSONEncoder
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext

from apps.audit.models import AuditLog
from apps.evidence.finalization import lock_evidence_for_attachment
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan, ReturnEvent
from apps.hardware_requests.workflow_errors import RequestValidationError, ReturnValidationError


def handover_fingerprint(data, *, contact):
    # The consumed guest proof is part of the exact retry, but never stored in the audit.
    payload = json.dumps([contact, data], cls=DjangoJSONEncoder, sort_keys=True)
    return salted_hmac("public-tool-handover-replay", payload, algorithm="sha256").hexdigest()


def replayed_handover(space, requester_id, evidence_id, fingerprint, *, returning):
    if not fingerprint or requester_id is None:
        return None
    action = "public_tool.returned" if returning else "public_tool.checked_out"
    evidence_field = "return_evidence_id" if returning else "request__issue_evidence_id"
    prior = PublicToolLoan.objects.select_related("request").filter(
        makerspace=space, requester_id=requester_id, source=PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT,
        request_id__isnull=False, **{evidence_field: evidence_id},
    ).first()
    if prior is None:
        return None
    verified = AuditLog.objects.filter(makerspace=space, action=action, target_id=str(prior.request_id),
                                       meta__handover_fingerprint=fingerprint).exists()
    return prior if verified else None


def _public_evidence(makerspace, requester, evidence_id, evidence_type):
    evidence = EvidencePhoto.objects.filter(
        pk=evidence_id,
        makerspace=makerspace,
        evidence_type=evidence_type,
        uploaded_by=requester,
    ).first()
    if evidence is None:
        raise RequestValidationError(gettext("Invalid evidence."), "evidence_invalid")
    return evidence


def _lock_unused_evidence(evidence, *, issue):
    if not lock_evidence_for_attachment(evidence.pk):
        error = RequestValidationError if issue else ReturnValidationError
        raise error(gettext("Evidence has expired under the retention policy."), "evidence_expired")
    if issue:
        if HardwareRequest.objects.filter(issue_evidence=evidence).exists():
            raise RequestValidationError(gettext("Evidence already used."), "evidence_used")
        return
    if (
        PublicToolLoan.objects.filter(return_evidence=evidence).exists()
        or ReturnEvent.objects.filter(evidence=evidence).exists()
    ):
        raise ReturnValidationError(gettext("Evidence already used."), "evidence_used")


