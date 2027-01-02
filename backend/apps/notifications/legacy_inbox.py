"""Snapshot legacy-only staff alerts without changing the shared feed contract."""

from uuid import NAMESPACE_URL, uuid4, uuid5

from apps.accounts import rbac
from apps.accounts.models import User
from apps.makerspaces.models import MakerspaceMembership
from apps.notifications.access import legacy_staff_feed_space
from apps.notifications.inbox import publish_inbox_hint, safe_link
from apps.notifications.models_inbox import NotificationInboxRow
from apps.notifications.preferences import personal_enabled
from apps.tenant_migration.gate_runtime import tenant_write
from django.db import transaction


#: Notices about the space itself (accounts, senders, reports, restores, keys, moves), not about lending.
_PLATFORM_NOTICES = ("platform.", "reports.", "backup.", "encryption.", "tenant_migration.")


def mirror_legacy_staff(makerspace, payload, *, source_intent="", readers=None, family="", required=False):
    event = payload["event"]
    from apps.integrations.notification_catalog import is_notification_enabled
    from rest_framework.exceptions import PermissionDenied

    family = family or ("printing" if event.startswith("machine_service.") else "stock" if event.startswith("stocktake.")
              else "api_access" if event == "email.failed" or event.startswith(_PLATFORM_NOTICES)
              else "hardware_requests")
    # A required warning asks no switch: not the category, not the person's own (decision 2425).
    matrix_enabled = not required and is_notification_enabled(makerspace, family, "in_app")
    # Direct hardware/printing alerts predate the opt-in matrix channel. Mirror them
    # unless the matrix already owns this edge, preventing both loss and duplication.
    if matrix_enabled and (event == "request.submitted" or event.startswith("machine_service.")):
        return
    if family not in {"hardware_requests", "printing"} and not matrix_enabled and not required:
        return
    memberships = rbac.scope_for_scheduled_work(MakerspaceMembership.staff_tracks.filter(
        makerspace=makerspace, status="active", user__is_active=True,
        user__access_status=User.AccessStatus.ACTIVE, user__is_tenant_dump_stub=False,
        **({} if required else {"receives_notifications": True}),
    )).select_related("user")
    event_key = uuid4()
    with tenant_write(makerspace.pk):
        for membership in memberships:
            user = membership.user
            if readers is not None:
                # The caller named who may act on this record; a personal row needs no shared-feed floor.
                if not readers(user):
                    continue
            else:
                try:
                    # Preserve exactly the old visibility floor, including machine-only denial.
                    legacy_staff_feed_space(user, makerspace.pk)
                except PermissionDenied:
                    continue
                from apps.notifications.legacy_feed_scope import event_visible
                if not event_visible(user, makerspace.pk, event, url_path=payload.get("url_path", "")):
                    continue
            if not required and not personal_enabled(makerspace, user.pk, family, "in_app", event=event):
                continue
            key = (uuid5(NAMESPACE_URL, f"p2:{source_intent}:u:{user.pk}")
                   if source_intent and (event.startswith(("stocktake.",) + _PLATFORM_NOTICES)
                                         or event == "email.failed") else event_key)
            _, created = NotificationInboxRow.objects.get_or_create(makerspace=makerspace, user=user, event_key=key,
                defaults={"feature": family, "event": event[:64], "title": payload["title"],
                          "summary": payload["body"][:12000], "link": safe_link(payload["url_path"])})
            if created:
                transaction.on_commit(lambda uid=user.pk: publish_inbox_hint(makerspace.pk, uid), robust=True)
