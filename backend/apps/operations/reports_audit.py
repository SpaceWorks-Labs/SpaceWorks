"""Builder for the ``audit-trail`` CSV: the same projection as the staff audit list.

Every row passes through ``apps.audit.presentation.project``, so the file can never show
a metadata path the API hides. The builder refuses ``makerspace_id=None`` as defense in
depth: even an internal caller that bypassed the aggregate-surface capability check
cannot flatten audit rows without their tenant.
"""

import json

from django.utils import timezone

from apps.audit.area_scope import scope_audit_rows
from apps.audit.guarded_entries import EntrySession, hidden_actor
from apps.audit.imported import NOT_CARRIED, actor_not_carried
from apps.audit.models import AuditLog
from apps.audit.presentation import project
from apps.operations.report_types import ReportResult

MAX_AUDIT_EXPORT_ROWS = 10_000
FIELDS = ("created_at", "actor", "action", "action_label", "target_type", "target_id", "meta")


def build_audit_trail(
    makerspace_id, *, limit=None, date_range=None, action=None, target_type=None,
    target_id=None, actor=None, viewer=None, stream=False, session=None,
):
    """``session`` is the reader's ``EntrySession``; without one the file is written for the narrowest."""
    if not makerspace_id:
        raise ValueError("The audit-trail report is tenant-only.")
    rows = AuditLog.objects.filter(makerspace_id=makerspace_id).select_related("actor")
    if viewer is not None:
        # #219e: the file holds the same rows the reader's audit list does.
        rows = scope_audit_rows(viewer, rows)
    session = session or EntrySession()
    rows = session.searchable(rows, {"actor": actor, "target_id": target_id})
    if date_range:
        start, end = date_range
        if start:
            rows = rows.filter(created_at__gte=start)
        if end:
            rows = rows.filter(created_at__lt=end)
    for lookup, value in (
        ("action", action), ("target_type", target_type), ("target_id", target_id),
        ("actor_id", actor),
    ):
        if value not in (None, ""):
            rows = rows.filter(**{lookup: value})
    rows = rows.order_by("-created_at", "-pk")
    if stream:
        # Read after the download is audited: stop at now, so the file never lists its own download.
        rows = rows.filter(created_at__lte=timezone.now())
        if limit is not None:
            rows = rows[:limit]
        return ReportResult(FIELDS, _audit_records(rows.iterator(chunk_size=1000), session))
    return ReportResult(FIELDS, list(_audit_records(rows[:MAX_AUDIT_EXPORT_ROWS], session)), {"row_cap": MAX_AUDIT_EXPORT_ROWS})


def _audit_records(rows, session):
    for row in rows:
        hidden = session.hides(row)
        projection = project(row)
        actor_obj = row.actor
        yield {
            "created_at": row.created_at,
            "actor": hidden_actor() if hidden else (actor_obj.get_full_name() or actor_obj.get_username()) if actor_obj
            else str(NOT_CARRIED) if actor_not_carried(row) else "",
            "action": row.action,
            "action_label": projection.action_label,
            "target_type": row.target_type,
            "target_id": "" if hidden else row.target_id,
            "meta": json.dumps({} if hidden else projection.meta, sort_keys=True, separators=(",", ":")),
        }
