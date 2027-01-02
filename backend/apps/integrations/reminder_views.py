"""Staff reminder messaging settings: single-message routing and per-kind wording (FEAT-MESSAGING).

Gating: the `notifications` module (404 when off, ahead of the 403) and the per-makerspace
`manage_makerspace` action, like every other notification settings surface. Every change is audited
with field names only -- never the typed copy, which a member could later see in their own mail.
"""
from django.db import transaction
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import gate_local_action
from apps.audit.services import record
from apps.makerspaces.member_unit_scope import is_narrowed, require_space_wide
from apps.makerspaces.models import Makerspace
from apps.makerspaces.platform import module_enabled
from apps.openapi_errors import errors
from apps.tenant_migration.gate_runtime import tenant_write
from .models_reminder_routing import ReminderRoutingSettings, ReminderWording
from .reminder_kinds import KINDS, KIND_KEYS, PLACEHOLDERS
from .reminder_nudges import SETTINGS_DEFAULTS
from .reminder_routing import DEFAULT_ORDER
from .reminder_wording import LIMITS, preview, validate_text

ROUTABLE = ("whatsapp", "sms", "telegram", "slack", "mattermost", "discord")


def _notifications_on(space_id):
    space = Makerspace.objects.get(pk=space_id)
    if not module_enabled(space, "notifications"):
        from apps.makerspaces.guards import module_off
        raise module_off("notifications", "Notifications are turned off for this makerspace.")
    return space


def staff_space(actor, makerspace_id):
    space = gate_local_action(actor, rbac.Action.MANAGE_MAKERSPACE, Makerspace.objects.all(), field="pk",
                              before=_notifications_on, pk=makerspace_id)
    return _notifications_on(space.pk)


class WordingInput(serializers.Serializer):
    email_subject = serializers.CharField(required=False, allow_blank=True, max_length=LIMITS["email_subject"])
    email_body = serializers.CharField(required=False, allow_blank=True, max_length=LIMITS["email_body"], trim_whitespace=False)
    short_text = serializers.CharField(required=False, allow_blank=True, max_length=LIMITS["short_text"], trim_whitespace=False)

    def validate(self, data):
        for field, value in data.items():
            validate_text(value, field)
        return data


class RoutingInput(serializers.Serializer):
    fallback_order = serializers.ListField(child=serializers.ChoiceField(choices=ROUTABLE), required=False, max_length=6)
    grace_ending_enabled = serializers.BooleanField(required=False)
    payment_pending_after_hours = serializers.IntegerField(required=False, min_value=0, max_value=720)
    application_waiting_after_days = serializers.IntegerField(required=False, min_value=0, max_value=60)

    def validate_fallback_order(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError(gettext("List each channel once."))
        return value


class SettingsInput(serializers.Serializer):
    routing = RoutingInput(required=False)
    wording = serializers.DictField(child=WordingInput(), required=False)

    def validate_wording(self, value):
        unknown = sorted(set(value) - set(KIND_KEYS))
        if unknown:
            raise serializers.ValidationError(gettext("Unknown reminder kind: %(kind)s.") % {"kind": unknown[0]})
        return value


class PreviewInput(serializers.Serializer):
    class Meta:
        ref_name = "ReminderPreviewInput"  # the judging preview owns "PreviewInput"

    kind = serializers.ChoiceField(choices=KIND_KEYS)
    email_subject = serializers.CharField(allow_blank=True, max_length=LIMITS["email_subject"], default="")
    email_body = serializers.CharField(allow_blank=True, max_length=LIMITS["email_body"], default="", trim_whitespace=False)
    short_text = serializers.CharField(allow_blank=True, max_length=LIMITS["short_text"], default="", trim_whitespace=False)

    def validate(self, data):
        for field in LIMITS:
            validate_text(data[field], field)
        return data


class WordingOutput(serializers.Serializer):
    email_subject = serializers.CharField()
    email_body = serializers.CharField()
    short_text = serializers.CharField()


class KindOutput(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    event = serializers.CharField()
    defaults = WordingOutput()
    custom = WordingOutput(allow_null=True)


class SettingsOutput(serializers.Serializer):
    can_edit = serializers.BooleanField(help_text="False for staff limited to a unit: they read, not change.")
    routing = serializers.DictField()
    available_channels = serializers.ListField(child=serializers.CharField())
    placeholders = serializers.ListField(child=serializers.CharField())
    kinds = KindOutput(many=True)
    whatsapp_note = serializers.CharField()


class PreviewOutput(serializers.Serializer):
    subject = serializers.CharField()
    body = serializers.CharField()
    short_text = serializers.CharField()
    sms = serializers.DictField()


def payload(space, actor):
    routing = ReminderRoutingSettings.objects.filter(makerspace=space).first()
    custom = {row.kind: row for row in ReminderWording.objects.filter(makerspace=space)}
    kinds = []
    for kind in KINDS:
        row = custom.get(kind.key)
        kinds.append({"key": kind.key, "label": gettext(kind.label), "event": kind.event,
            "defaults": {"email_subject": gettext(kind.subject), "email_body": gettext(kind.body),
                         "short_text": gettext(kind.short)},
            "custom": {"email_subject": row.email_subject, "email_body": row.email_body,
                       "short_text": row.short_text} if row else None})
    return {"can_edit": not is_narrowed(actor, space.pk, rbac.Action.MANAGE_MAKERSPACE),
            "routing": {"fallback_order": list(routing.fallback_order) if routing and routing.fallback_order else list(DEFAULT_ORDER),
                        **{name: getattr(routing, name) if routing else default for name, default in SETTINGS_DEFAULTS.items()}},
            "available_channels": list(ROUTABLE), "placeholders": list(PLACEHOLDERS), "kinds": kinds,
            "whatsapp_note": gettext("WhatsApp reminders outside the 24-hour reply window use the template your "
                                     "provider approved. Custom wording never changes that template.")}


@transaction.atomic
def save(actor, space, data):
    with tenant_write(space.pk):
        from apps.core.lock_order import lock_domain_parent, lock_makerspaces
        lock_makerspaces((space.pk,), role="write")
        if "routing" in data:
            row, _ = lock_domain_parent((space.pk,), ReminderRoutingSettings.objects.all(), role="write",
                                        strength="key_share").get_or_create(makerspace=space)
            changed = [name for name, value in data["routing"].items() if getattr(row, name) != value]
            for name in changed:
                setattr(row, name, data["routing"][name])
            if changed:
                row.updated_by = actor
                row.save()
                record(actor, "messaging.reminder_routing_changed", makerspace=space, target=row, meta={"fields": sorted(changed)})
        for kind, values in sorted(data.get("wording", {}).items()):
            row = ReminderWording.objects.select_for_update().filter(makerspace=space, kind=kind).first()
            if not any(v.strip() for v in values.values()) and set(values) == set(LIMITS):
                if row:
                    row.delete()
                    record(actor, "messaging.reminder_wording_removed", makerspace=space, target=space, meta={"kind": kind})
                continue
            row = row or ReminderWording(makerspace=space, kind=kind)
            changed = [name for name, value in values.items() if getattr(row, name) != value]
            if changed or row.pk is None:
                for name in changed:
                    setattr(row, name, values[name])
                row.updated_by = actor
                row.save()
                record(actor, "messaging.reminder_wording_changed", makerspace=space, target=row,
                       meta={"kind": kind, "fields": sorted(changed)})


class ReminderMessagingView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Read reminder settings", tags=["Messaging"], responses={200: SettingsOutput, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        return Response(SettingsOutput(payload(staff_space(request.user, makerspace_id), request.user)).data)

    @extend_schema(summary="Change reminder settings", tags=["Messaging"], request=SettingsInput, responses={200: SettingsOutput, **errors(400, 401, 403, 404, 423)})
    def patch(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id)
        require_space_wide(request.user, space.pk, rbac.Action.MANAGE_MAKERSPACE)  # decision 2240
        serializer = SettingsInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        save(request.user, space, serializer.validated_data)
        return Response(SettingsOutput(payload(space, request.user)).data)


class ReminderPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Preview reminder wording", tags=["Messaging"], request=PreviewInput, responses={200: PreviewOutput, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id)
        serializer = PreviewInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        return Response(PreviewOutput(preview(space, data["kind"], subject=data["email_subject"],
                                             body=data["email_body"], short=data["short_text"])).data)
