from datetime import datetime
from typing import TypedDict

from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from apps.integrations.models_destinations import (
    NotificationDestination,
    WEBHOOK_CHANNELS,
)
from apps.integrations.notification_enums import ChatNotificationChannel
from apps.integrations.webhook_validation import validate_webhook_url


def save_destination(destination):
    """Translate only the label constraint, after the failed savepoint is rolled back."""
    try:
        with transaction.atomic():
            destination.save()
    except IntegrityError as exc:
        if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != "uniq_notification_destination_label":
            raise
        raise serializers.ValidationError({"label": [UniqueValidator.message]}, code="unique") from exc


class DestinationScopeSerializer(serializers.Serializer):
    machine_type_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), required=False, max_length=1000
    )
    machine_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), required=False, max_length=1000)
    category_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), required=False, max_length=1000)


class _DestinationScope(TypedDict):
    machine_type_ids: list[int]
    machine_ids: list[int]
    category_ids: list[int]


class NotificationDestinationSerializer(serializers.ModelSerializer):
    # The credential is NEVER echoed. A webhook URL is a bearer secret: anyone who reads
    # it can post into the room. `credential_set` is what the console renders instead, the
    # same contract as the makerspace `*_set` booleans it replaces.
    credential_set = serializers.SerializerMethodField()
    signing_secret_set = serializers.SerializerMethodField()
    signing_secret_grace_until = serializers.SerializerMethodField()
    scope = serializers.SerializerMethodField()

    class Meta:
        model = NotificationDestination
        fields = (
            "id",
            "channel",
            "label",
            "telegram_chat_id",
            "is_active",
            "payload_version",
            "credential_set",
            "signing_secret_set",
            "signing_secret_grace_until",
            "scope",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_credential_set(self, obj) -> bool:
        return bool(obj.webhook_url or obj.telegram_chat_id)

    def get_signing_secret_set(self, obj) -> bool:
        return bool(obj.signing_secret)

    def get_signing_secret_grace_until(self, obj) -> datetime | None:
        """While a rotation's grace window is open, when the retiring secret stops verifying; else null."""
        from apps.integrations.webhook_secrets import live_previous_secret
        return obj.previous_secret_valid_until if live_previous_secret(obj) else None

    def get_scope(self, obj) -> _DestinationScope:
        return {
            "machine_type_ids": [row.machine_type_id for row in obj.machine_type_scopes.all()],
            "machine_ids": [row.machine_id for row in obj.machine_scopes.all()],
            "category_ids": [row.category_id for row in obj.category_scopes.all()],
        }


class NotificationDestinationWriteSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=ChatNotificationChannel.choices)
    label = serializers.CharField(max_length=80)
    # Write-only, and optional on update so an edit that only renames a room does not have
    # to re-enter a secret the caller cannot read back.
    webhook_url = serializers.CharField(
        required=False, allow_blank=True, write_only=True, max_length=2000
    )
    telegram_chat_id = serializers.CharField(
        required=False, allow_blank=True, max_length=64
    )
    # `webhook` channel only. Write-only and optional. Leave it out on create and the server generates a secret and
    # returns it once (parity E-B8); a value supplied here is stored as given and never echoed.
    signing_secret = serializers.CharField(
        required=False, allow_blank=True, write_only=True, min_length=16, max_length=512,
        trim_whitespace=False,
    )
    is_active = serializers.BooleanField(required=False)
    payload_version = serializers.ChoiceField(choices=(1, 2), required=False)
    scope = DestinationScopeSerializer(required=False)

    def validate_unique_label(self, makerspace, attrs):
        # Called under the shared tenant lock by both POST and PUT.
        duplicates = NotificationDestination.objects.filter(
            makerspace=makerspace, channel=attrs["channel"], label=attrs["label"],
        )
        existing = self.context.get("instance")
        if existing is not None:
            duplicates = duplicates.exclude(pk=existing.pk)
        if duplicates.exists():
            raise serializers.ValidationError({"label": [UniqueValidator.message]}, code="unique")

    def validate(self, attrs):
        existing = self.context.get("instance")
        channel = attrs.get("channel", existing.channel if existing else None)
        attrs["channel"] = channel
        if "is_active" not in self.initial_data:
            attrs.pop("is_active", None)
        chat_id = (attrs.get("telegram_chat_id", existing.telegram_chat_id if existing else "") or "").strip()
        webhook = (attrs.get("webhook_url") or "").strip()
        has_stored_webhook = bool(existing.webhook_url) if existing else False

        if channel == ChatNotificationChannel.TELEGRAM:
            if not chat_id:
                raise serializers.ValidationError(
                    {"telegram_chat_id": gettext("A Telegram destination needs a chat id.")}
                )
            if webhook:
                raise serializers.ValidationError(
                    {"webhook_url": gettext("Telegram destinations use a chat id, not a webhook.")}
                )
        elif channel in WEBHOOK_CHANNELS:
            if not (webhook or has_stored_webhook):
                raise serializers.ValidationError(
                    {"webhook_url": gettext("This channel needs an incoming-webhook URL.")}
                )
            if chat_id:
                raise serializers.ValidationError(
                    {"telegram_chat_id": gettext("Only Telegram destinations carry a chat id.")}
                )
            if webhook:
                # Key the SSRF/format failure to the field, like every other error in
                # this method: the console derives its per-field prompts from the error
                # body, and a bare ValidationError here lands in non_field_errors with
                # the field name stripped.
                try:
                    attrs["webhook_url"] = validate_webhook_url(webhook)
                except serializers.ValidationError as exc:
                    raise serializers.ValidationError({"webhook_url": exc.detail}) from exc
        secret = attrs.get("signing_secret") or ""
        if channel != ChatNotificationChannel.WEBHOOK and secret:
            raise serializers.ValidationError(
                {"signing_secret": gettext("Only signed-webhook destinations carry a signing secret.")}
            )
        if existing is not None and existing.channel != channel:
            # Changing a room's channel would leave a credential of the wrong shape and
            # silently repoint an operator's scope links at a different provider.
            raise serializers.ValidationError(
                {"channel": gettext("A destination's channel cannot be changed.")}
            )
        return attrs


class NotificationDestinationUpdateSerializer(NotificationDestinationWriteSerializer):
    channel = serializers.ChoiceField(choices=ChatNotificationChannel.choices, required=False)
