"""Why staff prepared a person's export (backend-reds-2-r2 F2).

The reason is typed text, so the audit view shows no field of it. The people who may prepare an export (the
caller has already checked `manage_members` and the person) read it beside the export itself.
"""
from apps.audit.models import AuditLog


def prepared_reason(space, job):
    if job is None:
        return ""
    meta = AuditLog.objects.filter(
        makerspace=space, action="subject_export.prepared_by_staff", target_id=str(job.pk),
    ).values_list("meta", flat=True).first()
    return str((meta or {}).get("reason") or "")
