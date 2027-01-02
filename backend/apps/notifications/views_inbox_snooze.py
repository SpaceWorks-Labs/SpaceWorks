"""Inbox snooze and archive (X38, `notifications.inbox_snooze`). Typed 404 `feature_disabled` while the switch is off (decision 525).

Snoozed rows leave the list and the unread count until `snoozed_until`; archived rows
leave them until restored. Switching the feature off keeps both columns and simply
shows every row again (no data loss). Each change is audited without the message text.
"""

from django.utils.translation import gettext
from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.integrations.reminder_routing import lock_notification_makerspaces
from apps.audit import services as audit
from apps.makerspaces.guards import feature_off
from apps.makerspaces.platform import feature_enabled
from apps.tenant_migration.gate_runtime import tenant_write

from .serializers_inbox import InboxSerializer
from .views_inbox import WRITE_ERRORS, InboxBase

FEATURE = "notifications.inbox_snooze"
MAX_SNOOZE = timedelta(days=30)


class InboxSnoozeSerializer(serializers.Serializer):
    until = serializers.DateTimeField(help_text="Show the message again at this time (at most 30 days ahead).")

    def validate_until(self, value):
        now = timezone.now()
        if not now < value <= now + MAX_SNOOZE:
            raise serializers.ValidationError(gettext("Choose a time in the next 30 days."))
        return value


def visible(rows, space, now=None):
    """The list/unread filter: hide snoozed and archived rows while the switch is on."""
    if not feature_enabled(space, FEATURE):
        return rows
    from django.db.models import Q
    now = now or timezone.now()
    return rows.filter(archived_on__isnull=True).filter(Q(snoozed_until__isnull=True) | Q(snoozed_until__lte=now))


def _audit_change(user, space, row, action):
    # Literal action names keep the audit presentation catalogue exact.
    if action == "snoozed":
        audit.record(user, "notification.inbox_snoozed", makerspace=space, target=space, meta={"row_id": row.pk})
    elif action == "archived":
        audit.record(user, "notification.inbox_archived", makerspace=space, target=space, meta={"row_id": row.pk})
    else:
        audit.record(user, "notification.inbox_restored", makerspace=space, target=space, meta={"row_id": row.pk})


class _InboxRowAction(InboxBase):
    action = ""

    def change(self, request, makerspace_id, pk, **values):
        self.owned_row(request, makerspace_id, pk)
        space, rows = self.rows(request, makerspace_id)
        if not feature_enabled(space, FEATURE):
            raise feature_off(FEATURE)
        with tenant_write(space.pk):
            lock_notification_makerspaces((space.pk,), role="write")
            row = get_object_or_404(rows.select_for_update(of=("self",)), pk=pk)
            for field, value in values.items():
                setattr(row, field, value)
            row.save(update_fields=list(values))
            _audit_change(request.user, space, row, self.action)
        return Response(InboxSerializer(row, context={"request": request}).data)


class InboxSnoozeView(_InboxRowAction):
    action = "snoozed"

    @extend_schema(summary="Snooze a personal inbox notification", tags=["Personal notifications"], request=InboxSnoozeSerializer,
                   responses={200: InboxSerializer, **WRITE_ERRORS})
    def post(self, request, makerspace_id, pk):
        self.owned_row(request, makerspace_id, pk)  # not yours is "not found", whatever the body says
        payload = InboxSnoozeSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self.change(request, makerspace_id, pk, snoozed_until=payload.validated_data["until"])


class InboxArchiveView(_InboxRowAction):
    action = "archived"

    @extend_schema(summary="Archive a personal inbox notification", tags=["Personal notifications"], request=None, responses={200: InboxSerializer, **WRITE_ERRORS})
    def post(self, request, makerspace_id, pk):
        return self.change(request, makerspace_id, pk, archived_on=timezone.now())


class InboxRestoreView(_InboxRowAction):
    action = "restored"

    @extend_schema(summary="Restore a personal inbox notification", tags=["Personal notifications"], request=None, responses={200: InboxSerializer, **WRITE_ERRORS},
                   description="Bring an archived or snoozed message back to the list now.")
    def post(self, request, makerspace_id, pk):
        return self.change(request, makerspace_id, pk, archived_on=None, snoozed_until=None)
