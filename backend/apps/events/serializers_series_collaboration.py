from django.utils import timezone
from rest_framework import serializers
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field

from apps.events.models import EventSeriesCollaborator


class SeriesCollaboratorReplaceSerializer(serializers.Serializer):
    slugs = serializers.ListField(child=serializers.SlugField(max_length=50), allow_empty=True, max_length=100)
    expected_slugs = serializers.ListField(
        child=serializers.SlugField(max_length=50), allow_empty=True, max_length=100, required=False,
        help_text="Optional. The current partner slugs as the caller saw them; a mismatch answers 409 stale_collaborators.",
    )


class SeriesCollaborationRespondSerializer(serializers.Serializer):
    accept = serializers.BooleanField()


class SeriesCollaboratorSerializer(serializers.ModelSerializer):
    series_id = serializers.IntegerField(read_only=True)
    makerspace_id = serializers.IntegerField(read_only=True)
    makerspace_name = serializers.CharField(source="makerspace.name", read_only=True)
    makerspace_slug = serializers.SlugField(source="makerspace.slug", read_only=True)
    invited_by_id = serializers.IntegerField(allow_null=True, read_only=True)
    responded_by_id = serializers.IntegerField(allow_null=True, read_only=True)

    class Meta:
        model = EventSeriesCollaborator
        fields = (
            "id", "series_id", "makerspace_id", "makerspace_name", "makerspace_slug",
            "status", "invited_by_id", "responded_by_id", "created_at", "responded_at",
        )
        read_only_fields = fields


class SeriesCollaborationInboxSerializer(serializers.ModelSerializer):
    series_id = serializers.IntegerField(read_only=True)
    series_title = serializers.CharField(source="series.title", read_only=True)
    host_name = serializers.CharField(source="series.makerspace.name", read_only=True)
    host_slug = serializers.SlugField(source="series.makerspace.slug", read_only=True)
    next_occurrence_at = serializers.SerializerMethodField()
    timezone_name = serializers.SerializerMethodField(help_text="The next occurrence's own clock, on which its time is shown.")

    class Meta:
        model = EventSeriesCollaborator
        fields = (
            "id", "series_id", "series_title", "host_name", "host_slug", "status",
            "next_occurrence_at", "timezone_name", "created_at", "responded_at",
        )
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.DATETIME)
    def get_next_occurrence_at(self, obj):
        return self._next_occurrence(obj)[0]

    def get_timezone_name(self, obj) -> str | None:
        return self._next_occurrence(obj)[1]

    def _next_occurrence(self, obj):
        """(start, zone) of the next published occurrence, read once per row; (None, None) without one."""
        if not hasattr(obj, "_next_occurrence"):
            obj._next_occurrence = (obj.series.occurrences.filter(status="published", starts_at__gte=timezone.now())
                                    .order_by("starts_at", "pk").values_list("starts_at", "timezone_name").first()) or (None, None)
        return obj._next_occurrence
