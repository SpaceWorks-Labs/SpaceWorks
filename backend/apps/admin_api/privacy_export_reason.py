"""Why staff prepared a person's export (backend-reds-2-r2 F2).

The reason is typed text, so the audit view shows no field of it. The people who may prepare an export (the
caller has already checked `manage_members` and the person) read it beside the export itself. It is about one
person, so a platform administrator needs an open personal-data window for it, as for the person's other details.
"""
from apps.accounts.pii_presentation import MASK, pii_visible
from apps.audit.models import AuditLog


def prepared_reason(viewer, space, job):
    if job is None:
        return ""
    meta = AuditLog.objects.filter(
        makerspace=space, action="subject_export.prepared_by_staff", target_id=str(job.pk),
    ).values_list("meta", flat=True).first()
    reason = str((meta or {}).get("reason") or "")
    return reason if not reason or pii_visible(viewer, space.pk, subject=job.requested_by_id) else MASK
