"""Staff CRUD for chat destinations (the rooms a makerspace posts into).

Console parity is not optional here: `/control/` is not proxied on the public frontend
port, so without this API a space manager could not create, credential or scope a room at
all. Every write is `MANAGE_MAKERSPACE` — a destination holds a bearer secret and decides
who sees a machine's alerts, which is makerspace configuration rather than machine work.
"""

from contextlib import contextmanager

from django.utils.translation import gettext
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspace
from apps.accounts import rbac
from apps.integrations import outbound_names
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.admin_api.serializers_notification_destinations import (
    NotificationDestinationSerializer,
    NotificationDestinationUpdateSerializer,
    NotificationDestinationWriteSerializer,
    save_destination,
)
from apps.audit import services as audit
from apps.constants import PRIVATE_NO_STORE_HEADERS
from apps.admin_api.notification_scope import ScopeTargetError, apply_scope, resolve_scope_ids
from apps.integrations.models_destinations import NotificationDestination
from apps.integrations.webhook_secrets import clear_previous, rotate_signing_secret
from apps.integrations.notification_enums import ChatNotificationChannel
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.servability import servable_queryset
from apps.openapi_errors import errors


def _makerspace(request, makerspace_id, *, write=False):
    makerspace = get_object_or_404(
        rbac.scope_by_visibility_or_action(request.user, rbac.Action.MANAGE_MAKERSPACE,
                                          servable_queryset(), field="id"), pk=makerspace_id,
    )
    require_action(request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace_id)
    if write:
        # Decision 2252: a destination receives the alerts of every unit, so staff limited to one change none.
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)
    return makerspace


def _queryset(makerspace):
    return NotificationDestination.objects.filter(makerspace=makerspace).prefetch_related(
        "machine_scopes", "machine_type_scopes", "category_scopes"
    )


@contextmanager
def _destination_write(makerspace, scope):
    """Validate targets before any write; destination, links and audit commit together."""
    from apps.inventory.models import Category
    from apps.machines.models import Machine, MachineType

    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
        try:
            if scope is not None:
                resolve_scope_ids(MachineType, scope.get("machine_type_ids"), makerspace, allow_global=True)
                resolve_scope_ids(Machine, scope.get("machine_ids"), makerspace)
                resolve_scope_ids(Category, scope.get("category_ids"), makerspace)
            yield makerspace
        except ScopeTargetError as exc:
            # Also unwind if apply_scope observes a target removed after preflight.
            raise ValidationError(
                {"detail": gettext("Unknown scope target."), "unknown": exc.missing}, code="invalid",
            ) from exc


@extend_schema(tags=["Makerspaces"], summary="List or create chat notification destinations")
class NotificationDestinationListView(APIView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "post", "head", "options"]

    @extend_schema(
        summary="List notification destinations",
        responses={
            200: NotificationDestinationSerializer(many=True),
            **errors(401, 403, 404),
        }
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        makerspace = _makerspace(request, makerspace_id)
        return Response(
            NotificationDestinationSerializer(_queryset(makerspace), many=True).data
        )

    @extend_schema(
        summary="Create a notification destination",
        request=NotificationDestinationWriteSerializer,
        responses={
            201: NotificationDestinationSerializer,
            400: OpenApiResponse(description="Invalid destination."),
            **errors(401, 403, 404, 409),
        },
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        makerspace = _makerspace(request, makerspace_id, write=True)
        payload = NotificationDestinationWriteSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        if outbound_names.destination_carries_names(data["channel"], data.get("payload_version", 1)):
            outbound_names.require_window(request.user, makerspace.pk)

        # A room on a channel whose module is uninstalled would accept the credential and
        # then SKIP every send — the same reason the matrix omits that column entirely.
        from apps.integrations.models import CHANNEL_MODULE_KEYS
        from apps.makerspaces.guards import require_module
        channel_key = CHANNEL_MODULE_KEYS.get(data["channel"])
        if channel_key:
            require_module(makerspace, channel_key)

        with _destination_write(makerspace, data.get("scope")) as makerspace:
            if channel_key:
                require_module(makerspace, channel_key)
            payload.validate_unique_label(makerspace, data)
            if data["channel"] == ChatNotificationChannel.WEBHOOK:
                # LM-3 (decision 284): the NUMBER of outbound webhook endpoints is a limit key; serialise
                # concurrent creators on the makerspace row, then refuse with the typed 409.
                from apps.managed_hosting.extra_quotas import check_extra_quota
                check_extra_quota(makerspace, "webhook_endpoints")
            destination = NotificationDestination(
                makerspace=makerspace,
                channel=data["channel"],
                label=data["label"],
                telegram_chat_id=(data.get("telegram_chat_id") or "").strip(),
                is_active=data.get("is_active", True),
                payload_version=data.get("payload_version", 1),
            )
            raw = (data.get("webhook_url") or "").strip()
            if raw:
                destination.set_webhook_url(raw)
            secret = data.get("signing_secret") or ""
            generated = ""
            if secret:
                destination.set_signing_secret(secret)
            elif data["channel"] == ChatNotificationChannel.WEBHOOK:
                # Parity E-B8: the server makes the secret; it is returned below, once, and never readable again.
                generated = rotate_signing_secret(destination)
            save_destination(destination)
            apply_scope(destination, data.get("scope"), makerspace)
            audit.record(
                request.user,
                "notification.destination_created",
                makerspace=makerspace,
                target=makerspace,
                meta={"channel": destination.channel, "label": destination.label,
                      "secret_generated": bool(generated)},
            )
        body = NotificationDestinationSerializer(destination).data
        if generated:
            body = {**body, "signing_secret": generated}
        return Response(body, status=status.HTTP_201_CREATED, headers=PRIVATE_NO_STORE_HEADERS)


@extend_schema(tags=["Makerspaces"], summary="Update or delete a chat notification destination")
class NotificationDestinationDetailView(APIView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["put", "delete", "head", "options"]

    def _destination(self, request, makerspace_id, destination_id):
        makerspace = _makerspace(request, makerspace_id, write=True)
        return makerspace, get_object_or_404(_queryset(makerspace), pk=destination_id)

    @extend_schema(
        summary="Update a notification destination",
        request=NotificationDestinationUpdateSerializer,
        responses={
            200: NotificationDestinationSerializer,
            400: OpenApiResponse(description="Invalid destination."),
            **errors(401, 403, 404, 409),
        },
    )
    def put(self, request, makerspace_id, destination_id, *args, **kwargs):
        makerspace, destination = self._destination(request, makerspace_id, destination_id)
        payload = NotificationDestinationUpdateSerializer(
            data=request.data, context={"instance": destination}
        )
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        version = data.get("payload_version", destination.payload_version)
        if (data.get("is_active", destination.is_active)  # switching a room off needs no window
                and outbound_names.destination_carries_names(destination.channel, version)):
            outbound_names.require_window(request.user, makerspace.pk)

        with _destination_write(makerspace, data.get("scope")) as makerspace:
            destination = get_object_or_404(_queryset(makerspace).select_for_update(), pk=destination_id)
            payload.validate_unique_label(makerspace, data)
            was_active = destination.is_active
            is_active = data.get("is_active", was_active)
            destination.label = data["label"]
            if "telegram_chat_id" in data:
                destination.telegram_chat_id = data["telegram_chat_id"].strip()
            destination.is_active = is_active
            destination.payload_version = data.get("payload_version", destination.payload_version)
            raw = (data.get("webhook_url") or "").strip()
            if raw:
                # Blank means "keep the stored credential": the caller cannot read it back,
                # so requiring it on every edit would force a re-entry to rename a room.
                destination.set_webhook_url(raw)
            secret = data.get("signing_secret") or ""
            if secret:
                destination.set_signing_secret(secret)
                clear_previous(destination)
            save_destination(destination)
            apply_scope(destination, data.get("scope"), makerspace)
            audit.record(
                request.user,
                "notification.destination_updated",
                makerspace=makerspace,
                target=makerspace,
                meta={
                    "destination_id": destination.pk,
                    "channel": destination.channel,
                    "credential_changed": bool(raw),
                    "is_active_before": was_active,
                    "is_active_after": is_active,
                },
            )
        destination = _queryset(makerspace).get(pk=destination.pk)
        return Response(NotificationDestinationSerializer(destination).data)

    @extend_schema(summary="Delete a notification destination", request=None,
        responses={
            204: OpenApiResponse(description="Destination removed."),
            **errors(401, 403, 404),
        }
    )
    def delete(self, request, makerspace_id, destination_id, *args, **kwargs):
        makerspace, destination = self._destination(request, makerspace_id, destination_id)
        label, channel = destination.label, destination.channel
        from apps.core.lock_order import lock_makerspaces

        with transaction.atomic():
            lock_makerspaces((makerspace.pk,), role="write")
            # Delivery history survives: NotificationDeliveryLog.destination is SET_NULL
            # and the label snapshot keeps past failures attributable to this room.
            destination.delete()
            audit.record(
                request.user,
                "notification.destination_deleted",
                makerspace=makerspace,
                target=makerspace,
                meta={"channel": channel, "label": label},
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
