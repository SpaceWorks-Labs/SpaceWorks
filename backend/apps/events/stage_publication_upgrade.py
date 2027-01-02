"""One-time backfill: which revision each published or retired stage form last published."""


def backfill_published_revisions(apps, schema_editor):
    definitions = apps.get_model("events", "EventStageForm")
    revisions = apps.get_model("events", "EventFormRevision")
    audits = apps.get_model("audit", "AuditLog")
    alias = schema_editor.connection.alias
    rows = definitions.objects.using(alias).filter(published_at__isnull=False,
                                                   published_revision_number__isnull=True)
    for row in rows.select_related("event", "current_revision").iterator():
        published = audits.objects.using(alias).filter(
            makerspace_id=row.event.makerspace_id, action="event.stage_form.published",
            target_type="events.eventstageform", target_id=str(row.pk)).order_by("-created_at", "-pk").first()
        history = revisions.objects.using(alias).filter(form_key="stage", selector_kind="stage", selector_id=row.pk)
        revision = history.filter(pk=(published.meta or {}).get("revision_id")).first() if published else None
        revision = revision or row.current_revision
        if revision is not None:
            definitions.objects.using(alias).filter(pk=row.pk).update(published_revision_number=revision.revision)
