import logging

from django.db import transaction

from apps.core.lock_order import makerspace_write_boundary

logger = logging.getLogger(__name__)


def emit_notification(makerspace, *, title, level="info", event="", body="", url_path="", source_intent=""):
    """Fail-safe emit of a staff Notification row.

    A notification write must NEVER break the underlying workflow/dispatch, so
    the whole body is guarded and the actual create is deferred to
    ``transaction.on_commit`` (a rolled-back workflow leaves no notification; when
    no transaction is open the callback runs immediately). No-ops when the
    makerspace has not opted into the ``notifications`` module.

    That one gate also covers a tombstoned deployment: ``module_enabled`` ANDs in
    ``module_available``, so every caller across the codebase stops emitting without
    any of them learning about tombstones. This is the payoff for putting the check
    at the chokepoint rather than at each call site.
    """
    try:
        if makerspace is None:
            return
        from apps.makerspaces.platform import module_enabled

        if not module_enabled(makerspace, "notifications"):
            return
        from apps.integrations.notification_catalog_sources import emit_live

        # The alert's own source module must be on too (#183B): a stocktake alert is
        # never written for a space that has switched stocktake off.
        if not emit_live(makerspace, event):
            return
        makerspace_id = makerspace.pk
        payload = {
            "level": level,
            "event": event,
            "title": (title or "")[:200],
            "body": body or "",
            "url_path": (url_path or "")[:300],
        }

        def _create():
            try:
                from apps.accounts import rbac
                from apps.makerspaces.servability import servable_queryset
                from apps.notifications.models import Notification

                # The workflow's HTTP boundary has ended when on_commit runs. Recheck
                # the current tenant and hold the late gate through both inbox writes.
                with makerspace_write_boundary((makerspace_id,), role="write"):
                    current = rbac.scope_notification_policy(
                        servable_queryset(), makerspace_id=makerspace_id, field="pk",
                    ).first()
                    if current is None or not module_enabled(current, "notifications") or not emit_live(current, event):
                        return
                    Notification.objects.create(makerspace_id=makerspace_id, **payload)
                    try:
                        with transaction.atomic():
                            from apps.notifications.legacy_inbox import mirror_legacy_staff
                            mirror_legacy_staff(current, payload, source_intent=source_intent)
                    except Exception:
                        # An optional personal mirror cannot roll back the legacy alert.
                        logger.warning("notification_legacy_mirror_failed", extra={"makerspace_id": makerspace_id})
            except Exception:
                logger.exception(
                    "notification_emit_create_failed",
                    extra={"makerspace_id": makerspace_id, "event": event},
                )

        transaction.on_commit(_create)
    except Exception:
        logger.exception("notification_emit_failed", extra={"event": event})
