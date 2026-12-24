"""What the stage-form console may offer a person, decided by the same rules as the commands.

`stage_workflow` needs `edit_details` (and full management for a blocking form);
`assignment_workflow` needs `manage_registrations` (the same full-management rule)
and a published revision to reassign to.
"""
from apps.accounts import rbac
from apps.events import event_authority
from apps.makerspaces.member_unit_scope import allowed_user_ids

from .projections import assignment_summary
from .publication import staged


def authoring_actions(actor, event):
    """Offered before a form exists."""
    if not event_authority.can(actor, event, "edit_details"):
        return []
    return ["stage_create", *(["stage_blocking_policy"] if event_authority.can_manage_grants(actor, event) else [])]


def definition_actions(actor, row):
    event = row.event
    if not event_authority.can(actor, event, "edit_details"):
        return []
    full = event_authority.can_manage_grants(actor, event)
    allowed = ["stage_blocking_policy"] if full else []
    blocking = "block" in (row.missed_action, staged(row).missed_action)
    if row.state == "retired" or blocking and not full:
        return allowed
    allowed.append("stage_edit")
    if row.current_revision_id:
        allowed.append("stage_publish")
    if row.state == "published":
        allowed.append("stage_retire")
        if row.current_revision_id:
            allowed.append("stage_activate")
    return allowed


def published_revisions(makerspace_id, definition_ids):
    """``{definition id: published revisions}``; publication is what the audit trail recorded."""
    from apps.audit.models import AuditLog
    from apps.events.programme.form_models import EventFormRevision
    published = {}
    for meta, at in AuditLog.objects.filter(
            makerspace_id=makerspace_id, action="event.stage_form.published", target_type="events.eventstageform",
            target_id__in=[str(pk) for pk in definition_ids]).order_by("created_at").values_list("meta", "created_at"):
        published.setdefault((meta.get("stage_form_id"), meta.get("revision_id")), at)
    found = {pk: [] for pk in definition_ids}
    for row in EventFormRevision.objects.filter(
            pk__in=[revision for _, revision in published], form_key="stage", selector_kind="stage",
            selector_id__in=definition_ids).order_by("revision"):
        at = published.get((row.selector_id, row.pk))
        if at is not None:
            found[row.selector_id].append({"id": row.pk, "revision": row.revision, "published_at": at})
    return found


def assignment_projector(actor, event, *, manager, organizer, finance):
    """One staff assignment row. The caller has already narrowed the rows to the actor's unit."""
    full = manager and event_authority.can_manage_grants(actor, event)
    finance_ids = allowed_user_ids(actor, event.makerspace_id, rbac.Action.VIEW_FINANCE) if finance else None
    revisions = {}

    def project(row):
        from .lifecycle import frozen_policy
        result = assignment_summary(row)
        policy = frozen_policy(row)
        may_manage = manager and (full or not (policy.required and policy.missed_action == "block"))
        if row.stage_form_id not in revisions:
            revisions.update(published_revisions(event.makerspace_id, [row.stage_form_id]))
        published = revisions[row.stage_form_id]
        revision = row.submitted_revision_number
        sees_finance = finance and (finance_ids is None or row.owner_member_id in finance_ids)
        prefix = f"/api/v1/admin/events/{row.event_id}/stage-responses/{result['response_id']}"
        detail_url = prefix + "/" if organizer and revision is not None else None
        finance_url = prefix + "/finance/" if sees_finance and revision is not None else None
        actions = []
        if may_manage:
            actions = [] if row.state == "cancelled" else ["cancel", "extend", "reopen"]
            actions += ["reassign"] if published else []
        response = getattr(row, "response", None)
        result.update(
            stage_form_version=row.stage_form.version,
            owner_label=row.owner_member.display_name or row.owner_member.username,
            published_revisions=published, current_submitted_revision=revision, response_revision=revision,
            submitted_revisions=sorted(item.revision for item in response.submitted_revisions.all())
            if response and (detail_url or finance_url) else [],
            organizer_detail_available=detail_url is not None, detail_url=detail_url,
            finance_detail_available=finance_url is not None, finance_detail_url=finance_url,
            allowed_actions=actions)
        return result

    return project
