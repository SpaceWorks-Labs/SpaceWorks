"""Request and response shapes for the space notice board."""
from datetime import datetime

from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.rbac import Action
from apps.makerspaces.colleague_names import staff_name
from apps.notifications.models_notices import SpaceNotice


def _web_link(value):
    if value and not value.lower().startswith(("http://", "https://")):
        raise serializers.ValidationError(gettext("Use an http or https link."))
    return value


# The standard date-time format requires an offset, which this field rejects.
@extend_schema_field({"type": "string", "format": "local-date-time", "example": "2026-12-03T09:30"})
class WallClockField(serializers.Field):
    """`YYYY-MM-DDTHH:MM` read as the SPACE's own wall clock (never the browser's); `null` clears."""

    def to_internal_value(self, data):
        try:
            wall = datetime.fromisoformat(str(data))
        except ValueError:
            raise serializers.ValidationError(gettext("Use YYYY-MM-DDTHH:MM.")) from None
        if wall.tzinfo is not None:
            raise serializers.ValidationError(gettext("Send the space's local time without a UTC offset."))
        return wall

    def to_representation(self, value):
        return value


class SpaceNoticeWriteSerializer(serializers.Serializer):
    """Create (all but `title` optional) and PATCH (every field optional) share one shape."""

    title = serializers.CharField(max_length=120, trim_whitespace=True)
    unit = serializers.IntegerField(required=False, allow_null=True, help_text="Member unit this notice is for; "
                                    "omitted: the whole space, or the caller's own unit for unit-limited staff.")
    body = serializers.CharField(max_length=2000, allow_blank=True, required=False, trim_whitespace=True)
    link_url = serializers.URLField(max_length=500, allow_blank=True, required=False, validators=[_web_link])
    link_label = serializers.CharField(max_length=60, allow_blank=True, required=False, trim_whitespace=True)
    pinned = serializers.BooleanField(required=False)
    audience = serializers.ChoiceField(choices=SpaceNotice.Audience.choices, required=False)
    starts_at = serializers.DateTimeField(required=False)
    ends_at = serializers.DateTimeField(required=False, allow_null=True)
    starts_local = WallClockField(required=False, help_text="Start as the space's wall clock; wins over `starts_at`.")
    ends_local = WallClockField(required=False, allow_null=True,
                                help_text="End as the space's wall clock; wins over `ends_at`.")


class SpaceNoticePatchSerializer(SpaceNoticeWriteSerializer):
    unit = None  # set once, at posting
    title = serializers.CharField(max_length=120, trim_whitespace=True, required=False)


class SpaceNoticeImageInputSerializer(serializers.Serializer):
    file = serializers.FileField(max_length=255)
    alt_text = serializers.CharField(max_length=200)


class SpaceNoticeStaffSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    has_image = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    dismissed_count = serializers.SerializerMethodField()
    starts_local = serializers.SerializerMethodField()
    ends_local = serializers.SerializerMethodField()
    unit_name = serializers.CharField(source="unit.name", default="", read_only=True)
    can_edit = serializers.SerializerMethodField(help_text="False when the notice speaks for more than the caller's "
                                                 "unit: every write answers 403 `unit_scope_forbids`.")

    class Meta:
        model = SpaceNotice
        fields = ("id", "title", "body", "link_url", "link_label", "pinned", "audience", "starts_at", "ends_at",
                  "starts_local", "ends_local", "status", "removed_at", "announced_at", "created_at", "updated_at", "created_by_name",
                  "dismissed_count", "has_image", "image_alt", "unit", "unit_name", "can_edit")
        read_only_fields = fields

    def get_can_edit(self, obj) -> bool:
        return getattr(obj, "can_edit", True)

    def get_status(self, obj) -> str:
        now = self.context["now"]
        if obj.removed_at is not None:
            return "removed"
        if obj.starts_at > now:
            return "scheduled"
        if obj.ends_at is not None and obj.ends_at <= now:
            return "ended"
        return "live"

    def _local(self, value):
        if value is None:
            return None
        from apps.makerspaces.local_time import to_local
        return to_local(self.context["space"], value).strftime("%Y-%m-%dT%H:%M")

    def get_starts_local(self, obj) -> str:
        return self._local(obj.starts_at)

    def get_ends_local(self, obj) -> str | None:
        return self._local(obj.ends_at)

    def get_created_by_name(self, obj) -> str:
        user = obj.created_by
        return staff_name(self.context, obj.makerspace_id, (Action.MANAGE_MEMBERS,), user,
                          (user.get_full_name() or user.email) if user else "")

    def get_dismissed_count(self, obj) -> int:
        return len(obj.dismissals.all())

    def get_has_image(self, obj) -> bool:
        return obj.image_asset_id is not None


class SpaceNoticeReaderSerializer(serializers.ModelSerializer):
    """What a member or visitor reads: no author, no audit fields, always labelled a space notice."""

    label = serializers.SerializerMethodField()
    has_image = serializers.SerializerMethodField()

    class Meta:
        model = SpaceNotice
        fields = ("id", "label", "title", "body", "link_url", "link_label", "pinned", "starts_at", "ends_at",
                  "has_image", "image_alt")
        read_only_fields = fields

    def get_label(self, obj) -> str:
        return "space_notice"

    def get_has_image(self, obj) -> bool:
        return obj.image_asset_id is not None


class SpaceNoticeStaffListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = SpaceNoticeStaffSerializer(many=True)
